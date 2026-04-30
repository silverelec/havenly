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

EXPECTED: dict[str, float] = {
    "transit": 5.0, "groceries": 3, "dining": 20, "nightlife": 8,
    "schools": 4, "childcare": 3, "health": 6, "recreation": 4,
    "parks": 3,
}

RADII: dict[str, int] = {
    "transit": 500, "groceries": 800, "dining": 500, "nightlife": 500,
    "schools": 1500, "childcare": 1000, "health": 2000, "recreation": 1000, "parks": 1000,
}

POI_CATS = ["groceries", "dining", "nightlife", "schools", "childcare", "health", "recreation", "parks"]

# ── Scoring math ──────────────────────────────────────────────────────────────

def log_score(count: float, expected: float) -> int:
    """Log-curve POI count → 0-100 score. Returns ~70 at the expected count."""
    return min(round(70 * math.log(count + 1) / math.log(expected + 1)), 100)


def compute_category_scores(raw: dict[str, int | float]) -> dict[str, int]:
    """Convert raw counts/rates to 0–100 scores."""
    scores: dict[str, int] = {}
    for cat in POI_CATS + ["transit"]:
        scores[cat] = log_score(raw[cat], EXPECTED[cat])
    crime_rate = raw["safety"]
    scores["safety"] = round(max(0.0, min(1.0 - crime_rate / 15000.0, 1.0)) * 100)
    return scores


def compute_persona_scores(cat_scores: dict[str, int]) -> dict[str, int]:
    """Compute one weighted score per persona."""
    return {
        persona: round(sum(cat_scores.get(cat, 0) * w for cat, w in weights.items()))
        for persona, weights in WEIGHTS.items()
    }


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
        raw[cat] = await conn.fetchval(
            """SELECT COALESCE(SUM(
                   1.0 - ST_Distance(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography) / $4
               ), 0)
               FROM poi_points
               WHERE category = $3
               AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography, $4)""",
            lat, lng, cat, float(RADII[cat]),
        )
    row = await conn.fetchrow(
        """SELECT AVG(rate_per_100k) AS avg_rate FROM crime_stats
           WHERE fsa = $1 AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)""",
        fsa.upper(),
    )
    raw["safety"] = float(row["avg_rate"]) if row and row["avg_rate"] else 5000.0
    return raw


# ── Main ──────────────────────────────────────────────────────────────────────

SEMAPHORE_SIZE = 10


async def score_one_fsa(
    pool: asyncpg.Pool,
    sem: asyncio.Semaphore,
    fsa: str,
    lat: float,
    lng: float,
    city: str | None,
) -> dict:
    async with sem:
        async with pool.acquire() as conn:
            raw = await fetch_raw_counts(conn, lat, lng, fsa)
    cat_scores = compute_category_scores(raw)
    persona_scores = compute_persona_scores(cat_scores)
    overall = round(sum(persona_scores.values()) / len(persona_scores))
    return {
        "fsa": fsa, "city": city, "lat": lat, "lng": lng,
        **{f"{cat}_score": score for cat, score in cat_scores.items()},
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
        # Load all distinct FSA centroids
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT DISTINCT ON (fsa) fsa, lat, lng, city FROM postal_centroids ORDER BY fsa"
            )
        log.info("Scoring %d FSAs...", len(rows))

        sem = asyncio.Semaphore(SEMAPHORE_SIZE)
        tasks = [
            score_one_fsa(pool, sem, r["fsa"], r["lat"], r["lng"], r["city"])
            for r in rows
        ]
        scored = await asyncio.gather(*tasks)
        scored = normalise_scores(list(scored))
        log.info("Scored %d FSAs, writing to fsa_scores...", len(scored))

        # TRUNCATE + INSERT in one transaction (atomic swap)
        async with pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("TRUNCATE TABLE fsa_scores")
                await conn.executemany(
                    """INSERT INTO fsa_scores (
                        fsa, city, lat, lng,
                        transit_score, groceries_score, dining_score, nightlife_score,
                        schools_score, childcare_score, health_score, recreation_score,
                        parks_score, safety_score,
                        solo_score, family_score, couple_score, retiree_score,
                        overall_score
                    ) VALUES (
                        $1, $2, $3, $4,
                        $5, $6, $7, $8, $9, $10, $11, $12, $13, $14,
                        $15, $16, $17, $18, $19
                    )""",
                    [
                        (
                            r["fsa"], r["city"], r["lat"], r["lng"],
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
