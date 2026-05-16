"""
ETL Step 6: Score all BC FSA centroids and write results to fsa_scores.
Run after load_to_postgres.py.

Usage:
    cd tools && python score_fsa.py
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import sys
from collections import defaultdict
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ── Scoring constants (mirrors api/scoring/weights.py and api/db/queries.py) ──

WEIGHTS: dict[str, dict[str, float]] = {
    "family":  {"transit": 0.10, "groceries": 0.15, "dining": 0.05, "nightlife": 0.00,
                "schools": 0.20, "childcare": 0.15, "health": 0.10, "recreation": 0.05,
                "parks": 0.10, "safety": 0.10},
    "solo":    {"transit": 0.15, "groceries": 0.10, "dining": 0.20, "nightlife": 0.20,
                "schools": 0.00, "childcare": 0.00, "health": 0.10, "recreation": 0.15,
                "parks": 0.05, "safety": 0.05},
    "couple":  {"transit": 0.15, "groceries": 0.10, "dining": 0.20, "nightlife": 0.15,
                "schools": 0.00, "childcare": 0.00, "health": 0.10, "recreation": 0.15,
                "parks": 0.10, "safety": 0.05},
    "retiree": {"transit": 0.15, "groceries": 0.20, "dining": 0.10, "nightlife": 0.00,
                "schools": 0.00, "childcare": 0.00, "health": 0.25, "recreation": 0.15,
                "parks": 0.05, "safety": 0.10},
}

CRIME_WEIGHTS: dict[str, dict[str, float]] = {
    "family":  {"violent": 0.80, "property": 0.20},
    "solo":    {"violent": 0.40, "property": 0.60},
    "couple":  {"violent": 0.40, "property": 0.60},
    "retiree": {"violent": 0.80, "property": 0.20},
}

EXPECTED: dict[str, float] = {
    "transit": 5.0, "groceries": 3, "dining": 20, "nightlife": 8,
    "schools": 4, "childcare": 3, "health": 6, "recreation": 4,
    "parks": 3,
}

RADII: dict[str, int] = {
    "transit": 500, "groceries": 800, "dining": 500, "nightlife": 500,
    "schools": 1500, "childcare": 1000, "health": 2000, "recreation": 1000, "parks": 1000,
}

RADII_BANDS: dict[str, list[tuple[int, float]]] = {
    "groceries": [(300, 1.0), (600, 0.6), (800, 0.3)],
    "parks":     [(300, 1.0), (600, 0.6), (1000, 0.3)],
    "childcare": [(500, 1.0), (750, 0.6), (1000, 0.3)],
}
_MULTIBAND_CATS = frozenset(RADII_BANDS)

POI_CATS = ["groceries", "dining", "nightlife", "schools", "childcare", "health", "recreation", "parks"]

# ── Scoring math ──────────────────────────────────────────────────────────────

def log_score(count: float, expected: float) -> int:
    """Log-curve POI count → 0-100 score. Returns ~70 at the expected count."""
    return min(round(70 * math.log(count + 1) / math.log(expected + 1)), 100)


def invert_crime_score(rate_per_100k: float, max_rate: float) -> int:
    return round(max(0, min(1 - rate_per_100k / max_rate, 1.0)) * 100)


def combined_crime_score(violent_rate: float, property_rate: float, persona: str) -> int:
    v = invert_crime_score(violent_rate, max_rate=2000)
    p = invert_crime_score(property_rate, max_rate=8000)
    cw = CRIME_WEIGHTS[persona]
    return round(cw["violent"] * v + cw["property"] * p)


def compute_category_scores(raw: dict) -> dict[str, int]:
    """Convert raw POI counts to 0–100 scores. Safety excluded (handled per-persona)."""
    scores: dict[str, int] = {}
    for cat in POI_CATS + ["transit"]:
        scores[cat] = log_score(raw[cat], EXPECTED[cat])
    return scores


def compute_persona_scores(
    cat_scores: dict[str, int],
    violent_rate: float,
    property_rate: float,
) -> dict[str, int]:
    result = {}
    for persona, weights in WEIGHTS.items():
        safety = combined_crime_score(violent_rate, property_rate, persona)
        full = {**cat_scores, "safety": safety}
        result[persona] = round(sum(full.get(cat, 0) * w for cat, w in weights.items()))
    return result


_CAT_COLS = [
    "transit_score", "groceries_score", "dining_score", "nightlife_score",
    "schools_score", "childcare_score", "health_score", "recreation_score",
    "parks_score", "safety_score",
]


def normalise_scores(scored: list[dict]) -> list[dict]:
    """Percentile-normalise the 10 category score columns within each city.

    Mutates the dicts in `scored` in place; do not retain references to the
    input after calling.
    """
    by_city: dict[str, list[dict]] = defaultdict(list)
    for row in scored:
        by_city[row["city"] or ""].append(row)

    result: list[dict] = []
    for city_rows in by_city.values():
        n = len(city_rows)
        for col in _CAT_COLS:
            raw_vals = [r[col] for r in city_rows]
            for row in city_rows:
                lower_count = sum(1 for v in raw_vals if v < row[col])
                row[col] = round(lower_count / n * 100)
        result.extend(city_rows)
    return result


# ── DB queries ────────────────────────────────────────────────────────────────

async def count_pois_multiband(conn: asyncpg.Connection, lat: float, lng: float, category: str) -> float:
    """Weighted POI count across distance bands. Inner band exclusive to avoid double-counting.

    Uses COUNT(*) — band weights (1.0/0.6/0.3) encode the distance gradient, making
    intra-band distance decay redundant.
    """
    bands = RADII_BANDS[category]
    total = 0.0
    for i, (radius, weight) in enumerate(bands):
        if i == 0:
            val = await conn.fetchval(
                """SELECT COUNT(*) FROM poi_points
                   WHERE category = $3
                   AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)""",
                lat, lng, category, float(radius),
            )
        else:
            inner = float(bands[i - 1][0])
            val = await conn.fetchval(
                """SELECT COUNT(*) FROM poi_points
                   WHERE category = $3
                   AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $5)
                   AND NOT ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)""",
                lat, lng, category, inner, float(radius),
            )
        total += weight * float(val)
    return total


async def fetch_raw_counts(conn: asyncpg.Connection, lat: float, lng: float, fsa: str) -> dict:
    """Run all 10 scoring queries sequentially on one connection."""
    raw: dict[str, int | float] = {}
    raw["transit"] = await conn.fetchval(
        """SELECT COALESCE(SUM(
               CASE WHEN route_type IN (0,1,2) THEN 3.0
                    WHEN route_type = 3        THEN 1.0
                    ELSE 0.5 END
           ), 0)
           FROM transit_stops
           WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography, $3)""",
        lat, lng, float(RADII["transit"]),
    )
    for cat in POI_CATS:
        if cat in _MULTIBAND_CATS:
            raw[cat] = await count_pois_multiband(conn, lat, lng, cat)
        else:
            raw[cat] = await conn.fetchval(
                """SELECT COALESCE(SUM(
                       1.0 - ST_Distance(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography) / $4
                   ), 0)
                   FROM poi_points
                   WHERE category = $3
                   AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography, $4)""",
                lat, lng, cat, float(RADII[cat]),
            )
    violent_row = await conn.fetchrow(
        """SELECT AVG(rate_per_100k) AS avg_rate FROM crime_stats
           WHERE fsa = $1
           AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)
           AND (incident_type ILIKE '%assault%' OR incident_type ILIKE '%robbery%'
                OR incident_type ILIKE '%homicide%')""",
        fsa.upper(),
    )
    property_row = await conn.fetchrow(
        """SELECT AVG(rate_per_100k) AS avg_rate FROM crime_stats
           WHERE fsa = $1
           AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)
           AND (incident_type ILIKE '%theft%' OR incident_type ILIKE '%break%'
                OR incident_type ILIKE '%vehicle%')""",
        fsa.upper(),
    )
    raw["safety"] = (
        float(violent_row["avg_rate"]) if violent_row and violent_row["avg_rate"] else 800.0,
        float(property_row["avg_rate"]) if property_row and property_row["avg_rate"] else 4000.0,
    )
    return raw


# ── Main ──────────────────────────────────────────────────────────────────────

SEMAPHORE_SIZE = 10


async def score_one_fsa(
    pool: asyncpg.Pool,
    sem: asyncio.Semaphore,
    postal_code: str,
    fsa: str,
    lat: float,
    lng: float,
    city: str | None,
) -> dict:
    async with sem:
        async with pool.acquire() as conn:
            raw = await fetch_raw_counts(conn, lat, lng, fsa)
    violent_rate, property_rate = raw["safety"]
    cat_scores = compute_category_scores(raw)
    persona_scores = compute_persona_scores(cat_scores, violent_rate, property_rate)
    family_safety = combined_crime_score(violent_rate, property_rate, "family")
    overall = round(sum(persona_scores.values()) / len(persona_scores))
    return {
        "postal_code": postal_code, "fsa": fsa, "city": city, "lat": lat, "lng": lng,
        **{f"{cat}_score": score for cat, score in cat_scores.items()},
        "safety_score": family_safety,  # family weights used as conservative default for tag display
        **{f"{persona}_score": score for persona, score in persona_scores.items()},
        "overall_score": overall,
    }


async def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        log.error("DATABASE_URL not set")
        sys.exit(1)

    pool = await asyncpg.create_pool(dsn, min_size=5, max_size=20)
    try:
        # Load every postal code (full precision — one row per 6-digit code)
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT postal_code, fsa, lat, lng, city FROM postal_centroids ORDER BY postal_code"
            )
        log.info("Scoring %d postal codes...", len(rows))

        sem = asyncio.Semaphore(SEMAPHORE_SIZE)
        tasks = [
            score_one_fsa(pool, sem, r["postal_code"], r["fsa"], r["lat"], r["lng"], r["city"])
            for r in rows
        ]
        scored = await asyncio.gather(*tasks)
        scored = normalise_scores(list(scored))
        log.info("Scored %d postal codes, writing to fsa_scores...", len(scored))

        # TRUNCATE + INSERT in one transaction (atomic swap)
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("TRUNCATE TABLE fsa_scores")
                await conn.executemany(
                    """INSERT INTO fsa_scores (
                        postal_code, fsa, city, lat, lng,
                        transit_score, groceries_score, dining_score, nightlife_score,
                        schools_score, childcare_score, health_score, recreation_score,
                        parks_score, safety_score,
                        solo_score, family_score, couple_score, retiree_score,
                        overall_score
                    ) VALUES (
                        $1, $2, $3, $4, $5,
                        $6, $7, $8, $9, $10, $11, $12, $13, $14, $15,
                        $16, $17, $18, $19, $20
                    )""",
                    [
                        (
                            r["postal_code"], r["fsa"], r["city"], r["lat"], r["lng"],
                            r["transit_score"], r["groceries_score"], r["dining_score"],
                            r["nightlife_score"], r["schools_score"], r["childcare_score"],
                            r["health_score"], r["recreation_score"], r["parks_score"],
                            r["safety_score"], r["solo_score"], r["family_score"],
                            r["couple_score"], r["retiree_score"], r["overall_score"],
                        )
                        for r in scored
                    ],
                )
        log.info("fsa_scores updated. %d rows written.", len(scored))
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
