# Full Postal Code Precision Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace FSA-level (3-char) scoring with full 6-digit postal code precision, so each postal code like `V5C0L5` gets its own unique score instead of sharing one with all of `V5C`.

**Architecture:** A new ETL script reads `data/CanadianPostalCodes202403.csv` (stripping the space in each code) to replace the shapefile-based centroid loader. The `fsa_scores` table schema changes its PK from `fsa VARCHAR(3)` to `postal_code VARCHAR(6)`. The scoring script iterates every postal code row instead of one centroid per FSA. The API picks router gets a one-line update to read `postal_code` instead of `fsa`. The DB is dropped and re-seeded.

**Tech Stack:** Python 3.11+, psycopg2, asyncpg, PostGIS, FastAPI. No new dependencies.

---

## File Map

| Action | File | What changes |
|--------|------|--------------|
| **Create** | `tools/load_postal_codes.py` | New ETL step — reads CSV, strips space, maps FSA→city, writes `.tmp/postal_centroids.csv` |
| **Modify** | `schema.sql` | `fsa_scores` PK becomes `postal_code VARCHAR(6)`, adds `fsa VARCHAR(3)` column |
| **Modify** | `tools/score_fsa.py` | Queries every postal code (not distinct FSAs); stores `postal_code` as PK in fsa_scores |
| **Modify** | `api/db/queries.py` | `get_fsa_scores_by_city()` rows now carry `postal_code`; `get_postal_centroid()` prefers exact-match |
| **Modify** | `api/routers/picks.py` | `row['fsa']` → `row['postal_code']` in PickItem construction |
| **Modify** | `api/geocoding.py` | Fallback step 4 tries exact `postal_code` lookup before FSA-level lookup |
| **No change** | `tools/load_to_postgres.py` | Reads the same `.tmp/postal_centroids.csv` format — no touch needed |
| **No change** | `tools/fetch_osm_pois.py`, `fetch_statscan_crime.py`, `fetch_gtfs_transit.py` | Data already in `.tmp/` — re-use as-is |
| **No change** | `api/routers/scan.py`, `api/scoring/engine.py`, `api/scoring/weights.py` | Scan computes live spatial scores; unchanged |

---

## Task 1: Create `tools/load_postal_codes.py`

**Files:**
- Create: `tools/load_postal_codes.py`

This replaces `tools/load_postal_centroids.py` as the source of `.tmp/postal_centroids.csv`. It reads from the CSV in `data/`, not from a StatCan shapefile. The FSA→city mapping dict is copied from the old script.

- [ ] **Step 1: Create the file**

```python
"""
load_postal_codes.py
Reads data/CanadianPostalCodes202403.csv and outputs full-precision postal centroids.

Input:  data/CanadianPostalCodes202403.csv
Output: .tmp/postal_centroids.csv  (columns: postal_code, fsa, lat, lng, city)

Replaces load_postal_centroids.py (shapefile-based FSA centroids).
Postal codes in the CSV have a space (e.g. "V5C 0L5"); we strip it to "V5C0L5".
"""

import csv
import logging
import sys
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent
CSV_PATH = PROJECT_ROOT / "data" / "CanadianPostalCodes202403.csv"
OUT_PATH = PROJECT_ROOT / ".tmp" / "postal_centroids.csv"

FSA_TO_CITY: dict[str, str] = {
    # Vancouver
    "V5K": "Vancouver", "V5L": "Vancouver", "V5M": "Vancouver", "V5N": "Vancouver",
    "V5P": "Vancouver", "V5R": "Vancouver", "V5S": "Vancouver", "V5T": "Vancouver",
    "V5V": "Vancouver", "V5W": "Vancouver", "V5X": "Vancouver", "V5Y": "Vancouver",
    "V5Z": "Vancouver", "V6A": "Vancouver", "V6B": "Vancouver", "V6C": "Vancouver",
    "V6E": "Vancouver", "V6G": "Vancouver", "V6H": "Vancouver", "V6J": "Vancouver",
    "V6K": "Vancouver", "V6L": "Vancouver", "V6M": "Vancouver", "V6N": "Vancouver",
    "V6P": "Vancouver", "V6R": "Vancouver", "V6S": "Vancouver", "V6T": "Vancouver",
    "V6Z": "Vancouver",
    # Burnaby
    "V3J": "Burnaby", "V3N": "Burnaby", "V5A": "Burnaby", "V5B": "Burnaby",
    "V5C": "Burnaby", "V5E": "Burnaby", "V5G": "Burnaby", "V5H": "Burnaby",
    "V5J": "Burnaby",
    # Surrey
    "V3R": "Surrey", "V3S": "Surrey", "V3T": "Surrey", "V3V": "Surrey",
    "V3W": "Surrey", "V3X": "Surrey", "V3Z": "Surrey", "V4A": "Surrey",
    # Richmond
    "V6V": "Richmond", "V6W": "Richmond", "V6X": "Richmond", "V6Y": "Richmond",
    "V7A": "Richmond", "V7B": "Richmond", "V7C": "Richmond",
    # North Vancouver
    "V7G": "North Vancouver", "V7H": "North Vancouver", "V7J": "North Vancouver",
    "V7K": "North Vancouver", "V7L": "North Vancouver", "V7M": "North Vancouver",
    "V7N": "North Vancouver", "V7P": "North Vancouver", "V7R": "North Vancouver",
    # West Vancouver
    "V7S": "West Vancouver", "V7T": "West Vancouver", "V7V": "West Vancouver",
    "V7W": "West Vancouver",
    # Victoria
    "V8N": "Victoria", "V8P": "Victoria", "V8R": "Victoria", "V8S": "Victoria",
    "V8T": "Victoria", "V8V": "Victoria", "V8W": "Victoria", "V8X": "Victoria",
    "V8Y": "Victoria", "V8Z": "Victoria", "V9A": "Victoria", "V9B": "Victoria",
    # Coquitlam / Port Coquitlam
    "V3B": "Coquitlam", "V3C": "Coquitlam", "V3E": "Coquitlam", "V3K": "Coquitlam",
    # Langley
    "V1M": "Langley", "V2Y": "Langley", "V2Z": "Langley",
    # Abbotsford
    "V2S": "Abbotsford", "V2T": "Abbotsford",
    # Kelowna
    "V1W": "Kelowna", "V1X": "Kelowna", "V1Y": "Kelowna",
    # Kamloops
    "V2B": "Kamloops", "V2C": "Kamloops", "V2E": "Kamloops",
    # Prince George
    "V2K": "Prince George", "V2L": "Prince George", "V2M": "Prince George",
    # Nanaimo
    "V9R": "Nanaimo", "V9S": "Nanaimo", "V9T": "Nanaimo",
}


def main() -> None:
    if not CSV_PATH.exists():
        log.error("CSV not found: %s", CSV_PATH)
        sys.exit(1)

    OUT_PATH.parent.mkdir(exist_ok=True)

    rows_out: list[dict] = []
    skipped = 0

    with open(CSV_PATH, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if row["PROVINCE_ABBR"] != "BC":
                continue
            raw_code = row["POSTAL_CODE"]
            postal_code = raw_code.replace(" ", "").upper()
            if len(postal_code) != 6:
                log.warning("Unexpected postal code length, skipping: %r", raw_code)
                skipped += 1
                continue
            fsa = postal_code[:3]
            try:
                lat = float(row["LATITUDE"])
                lng = float(row["LONGITUDE"])
            except ValueError:
                log.warning("Bad coordinates for %s, skipping", postal_code)
                skipped += 1
                continue
            city = FSA_TO_CITY.get(fsa)
            rows_out.append({
                "postal_code": postal_code,
                "fsa": fsa,
                "lat": lat,
                "lng": lng,
                "city": city or "",
            })

    log.info("BC postal codes loaded: %d (skipped %d)", len(rows_out), skipped)

    with open(OUT_PATH, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["postal_code", "fsa", "lat", "lng", "city"])
        writer.writeheader()
        writer.writerows(rows_out)

    log.info("Written to %s", OUT_PATH)
    unmapped = sum(1 for r in rows_out if not r["city"])
    if unmapped:
        log.warning("%d postal codes have no city mapping", unmapped)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify it runs and produces the right output**

```
cd "c:\Users\Rahul\Documents\Agentic Workflows\Real Estate Neighbourhood Scan"
python tools/load_postal_codes.py
```

Expected output (approx):
```
2026-05-15 ... [INFO] BC postal codes loaded: XXXX (skipped 0)
2026-05-15 ... [INFO] Written to .tmp\postal_centroids.csv
```

Then spot-check the output:
```
head -5 .tmp/postal_centroids.csv
```
Expected: header `postal_code,fsa,lat,lng,city` and rows like `V5C0L5,V5C,49.259..,-123.00..,Burnaby`.
Verify NO spaces in `postal_code` column.
Verify `postal_code` is exactly 6 characters per row.

- [ ] **Step 3: Commit**

```bash
git add tools/load_postal_codes.py
git commit -m "feat: load full postal codes from CSV instead of shapefile FSA centroids"
```

---

## Task 2: Update `schema.sql` — change `fsa_scores` PK to `postal_code`

**Files:**
- Modify: `schema.sql:69-99`

The `fsa_scores` table currently has `fsa VARCHAR(3) PRIMARY KEY`. We need `postal_code VARCHAR(6) PRIMARY KEY` plus a `fsa VARCHAR(3)` column (used for crime lookup and display). The indexes switch from `fsa` to `postal_code` where appropriate; the city+score composite indexes are unchanged in structure.

- [ ] **Step 1: Replace the `fsa_scores` block in schema.sql**

Find this block (lines 69–99):
```sql
-- ── fsa_scores ────────────────────────────────────────────────────────────────
-- Pre-computed neighbourhood scores per FSA. Written by tools/score_fsa.py
-- after every ETL run. Picked up directly by /api/picks and cached by /api/scan.
CREATE TABLE IF NOT EXISTS fsa_scores (
    fsa              VARCHAR(3)   NOT NULL PRIMARY KEY,
    city             VARCHAR(100),
    lat              FLOAT        NOT NULL,
    lng              FLOAT        NOT NULL,
    transit_score    INT          NOT NULL,
    groceries_score  INT          NOT NULL,
    dining_score     INT          NOT NULL,
    nightlife_score  INT          NOT NULL,
    schools_score    INT          NOT NULL,
    childcare_score  INT          NOT NULL,
    health_score     INT          NOT NULL,
    recreation_score INT          NOT NULL,
    parks_score      INT          NOT NULL,
    safety_score     INT          NOT NULL,
    solo_score       INT          NOT NULL,
    family_score     INT          NOT NULL,
    couple_score     INT          NOT NULL,
    retiree_score    INT          NOT NULL,
    overall_score    INT          NOT NULL,
    computed_at      TIMESTAMP    NOT NULL DEFAULT NOW()
);

-- One index per persona so ORDER BY {persona}_score DESC on a city filter is a single index scan.
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_solo    ON fsa_scores(city, solo_score    DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_family  ON fsa_scores(city, family_score  DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_couple  ON fsa_scores(city, couple_score  DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_retiree ON fsa_scores(city, retiree_score DESC);
```

Replace with:
```sql
-- ── fsa_scores ────────────────────────────────────────────────────────────────
-- Pre-computed neighbourhood scores per full postal code. Written by tools/score_fsa.py
-- after every ETL run. Picked up directly by /api/picks and cached by /api/scan.
CREATE TABLE IF NOT EXISTS fsa_scores (
    postal_code      VARCHAR(6)   NOT NULL PRIMARY KEY,  -- e.g. V5C0L5
    fsa              VARCHAR(3)   NOT NULL,               -- first 3 chars, e.g. V5C
    city             VARCHAR(100),
    lat              FLOAT        NOT NULL,
    lng              FLOAT        NOT NULL,
    transit_score    INT          NOT NULL,
    groceries_score  INT          NOT NULL,
    dining_score     INT          NOT NULL,
    nightlife_score  INT          NOT NULL,
    schools_score    INT          NOT NULL,
    childcare_score  INT          NOT NULL,
    health_score     INT          NOT NULL,
    recreation_score INT          NOT NULL,
    parks_score      INT          NOT NULL,
    safety_score     INT          NOT NULL,
    solo_score       INT          NOT NULL,
    family_score     INT          NOT NULL,
    couple_score     INT          NOT NULL,
    retiree_score    INT          NOT NULL,
    overall_score    INT          NOT NULL,
    computed_at      TIMESTAMP    NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_fsa_scores_fsa          ON fsa_scores(fsa);
-- One index per persona so ORDER BY {persona}_score DESC on a city filter is a single index scan.
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_solo    ON fsa_scores(city, solo_score    DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_family  ON fsa_scores(city, family_score  DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_couple  ON fsa_scores(city, couple_score  DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_retiree ON fsa_scores(city, retiree_score DESC);
```

- [ ] **Step 2: Commit**

```bash
git add schema.sql
git commit -m "feat: fsa_scores PK → postal_code VARCHAR(6), add fsa column"
```

---

## Task 3: Update `tools/score_fsa.py` — score every postal code

**Files:**
- Modify: `tools/score_fsa.py:218-307` (the `main()` function and `score_one_fsa()`)

Two changes:
1. The query in `main()` loads every postal code row (not `DISTINCT ON (fsa)`).
2. `score_one_fsa()` receives and stores `postal_code` as well as `fsa`.
3. The INSERT adds the `postal_code` column and value.

- [ ] **Step 1: Update `score_one_fsa` signature and return dict**

Find (lines 223–245):
```python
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
    violent_rate, property_rate = raw["safety"]
    cat_scores = compute_category_scores(raw)
    persona_scores = compute_persona_scores(cat_scores, violent_rate, property_rate)
    family_safety = combined_crime_score(violent_rate, property_rate, "family")
    overall = round(sum(persona_scores.values()) / len(persona_scores))
    return {
        "fsa": fsa, "city": city, "lat": lat, "lng": lng,
        **{f"{cat}_score": score for cat, score in cat_scores.items()},
        "safety_score": family_safety,  # family weights used as conservative default for tag display
        **{f"{persona}_score": score for persona, score in persona_scores.items()},
        "overall_score": overall,
    }
```

Replace with:
```python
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
```

- [ ] **Step 2: Update `main()` — load all postal codes and pass postal_code to scorer**

Find (lines 248–301):
```python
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
```

Replace with:
```python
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
```

- [ ] **Step 3: Commit**

```bash
git add tools/score_fsa.py
git commit -m "feat: score each full postal code instead of one FSA centroid"
```

---

## Task 4: Update `api/db/queries.py` — use `postal_code` column

**Files:**
- Modify: `api/db/queries.py:33-38` (`get_postal_centroid`)
- Modify: `api/db/queries.py:190-208` (`get_fsa_scores_by_city` — no SQL change, just ensure callers know `postal_code` is in the row)

`get_postal_centroid()` currently queries `WHERE fsa = LEFT($1, 3)` — this returns any postal code matching the FSA, not the precise one. Now that `postal_centroids` has one row per full code, we can do an exact match first and fall back to FSA.

`get_fsa_scores_by_city()` does `SELECT *` so it already returns `postal_code` once the schema and data are updated — no SQL change needed, but update the docstring to reflect the new column.

- [ ] **Step 1: Update `get_postal_centroid`**

Find (lines 33–38):
```python
async def get_postal_centroid(conn: asyncpg.Connection, postal: str) -> dict | None:
    row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE fsa = LEFT($1, 3)",
        postal.upper().replace(" ", ""),
    )
    return dict(row) if row else None
```

Replace with:
```python
async def get_postal_centroid(conn: asyncpg.Connection, postal: str) -> dict | None:
    clean = postal.upper().replace(" ", "")
    row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE postal_code = $1",
        clean,
    )
    if row:
        return dict(row)
    # Fall back to any postal code in the same FSA
    row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE fsa = $1 LIMIT 1",
        clean[:3],
    )
    return dict(row) if row else None
```

- [ ] **Step 2: Update `get_fsa_scores_by_city` docstring**

Find (lines 190–208):
```python
async def get_fsa_scores_by_city(
    conn: asyncpg.Connection,
    city: str,
    persona: str,
    limit: int = 5,
) -> list[dict]:
    """
    Returns top `limit` FSAs in `city` ordered by `persona` score descending.
    Persona is validated against a whitelist before use in the query column name.
    """
```

Replace with:
```python
async def get_fsa_scores_by_city(
    conn: asyncpg.Connection,
    city: str,
    persona: str,
    limit: int = 5,
) -> list[dict]:
    """
    Returns top `limit` postal codes in `city` ordered by `persona` score descending.
    Each dict includes `postal_code` (6-char), `fsa` (3-char), and all score columns.
    Persona is validated against a whitelist before use in the query column name.
    """
```

- [ ] **Step 3: Commit**

```bash
git add api/db/queries.py
git commit -m "feat: queries use full postal_code lookup; update get_postal_centroid precision"
```

---

## Task 5: Update `api/routers/picks.py` — use `postal_code` instead of `fsa`

**Files:**
- Modify: `api/routers/picks.py:84-94`

The `fsa_scores` rows now have `postal_code` as PK. Two references to `row['fsa']` in the list comprehension need to change.

- [ ] **Step 1: Update the list comprehension**

Find (lines 84–94):
```python
    return [
        PickItem(
            rank=i + 1,
            neighbourhood=f"{city_name} · {row['fsa']}",
            postal_prefix=row["fsa"],
            tags=_derive_tags(row),
            persona_score=row[f"{persona}_score"],
            overall_score=row["overall_score"],
        )
        for i, row in enumerate(rows)
    ]
```

Replace with:
```python
    return [
        PickItem(
            rank=i + 1,
            neighbourhood=f"{city_name} · {row['postal_code']}",
            postal_prefix=row["postal_code"],
            tags=_derive_tags(row),
            persona_score=row[f"{persona}_score"],
            overall_score=row["overall_score"],
        )
        for i, row in enumerate(rows)
    ]
```

- [ ] **Step 2: Commit**

```bash
git add api/routers/picks.py
git commit -m "feat: picks returns full postal_code in neighbourhood and postal_prefix fields"
```

---

## Task 6: Update `api/geocoding.py` — exact postal lookup in fallback step 4

**Files:**
- Modify: `api/geocoding.py:60-68`

The fallback in step 4 currently queries `postal_centroids WHERE fsa = $1 LIMIT 1` — this returns any postal code for the FSA. Now that we have full postal codes in the table, we can do an exact lookup first, giving precise coordinates even in the fallback case.

- [ ] **Step 1: Update step 4 fallback**

Find (lines 60–68):
```python
    # 4. StatCan FSA centroid — last resort, deliberately not cached so future
    #    Nominatim coverage improvements are picked up on the next request
    fsa_row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE fsa = $1 LIMIT 1",
        fsa,
    )
    if not fsa_row:
        raise HTTPException(404, f"Postal code {postal_clean!r} not found.")

    return {"lat": fsa_row["lat"], "lng": fsa_row["lng"], "city": fsa_row["city"] or ""}
```

Replace with:
```python
    # 4. CSV-sourced postal centroid — exact match first, then any postal in the FSA.
    #    Deliberately not cached so future Nominatim coverage improvements are picked up.
    fsa_row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE postal_code = $1",
        postal_clean,
    )
    if not fsa_row:
        fsa_row = await conn.fetchrow(
            "SELECT lat, lng, city FROM postal_centroids WHERE fsa = $1 LIMIT 1",
            fsa,
        )
    if not fsa_row:
        raise HTTPException(404, f"Postal code {postal_clean!r} not found.")

    return {"lat": fsa_row["lat"], "lng": fsa_row["lng"], "city": fsa_row["city"] or ""}
```

- [ ] **Step 2: Commit**

```bash
git add api/geocoding.py
git commit -m "feat: geocoding fallback uses exact postal_code lookup before FSA-level"
```

---

## Task 7: Drop DB, apply new schema, run ETL

This is the data reset. Run each command manually and confirm each step succeeds before continuing.

> **Note:** The OSM, crime, and GTFS `.tmp/` files from the previous ETL run can be reused as-is — only `postal_centroids.csv` changes. If `.tmp/` files do not exist, run the fetch scripts first.

- [ ] **Step 1: Drop and recreate the DB**

```sql
-- Connect as superuser (e.g. psql -U postgres)
DROP DATABASE IF EXISTS havenly;
CREATE DATABASE havenly;
\c havenly
```

Or if you prefer to keep the DB and just drop all tables:
```sql
\c havenly
DROP TABLE IF EXISTS fsa_scores, postal_geocache, crime_stats, transit_stops, poi_points, postal_centroids CASCADE;
```

- [ ] **Step 2: Apply the updated schema**

```
psql $DATABASE_URL -f schema.sql
```

Expected output: a series of `CREATE TABLE`, `CREATE INDEX` lines, no errors.

- [ ] **Step 3: Generate new `postal_centroids.csv` from the CSV**

```
python tools/load_postal_codes.py
```

Expected: `BC postal codes loaded: XXXX` (should be several thousand rows for BC).

- [ ] **Step 4: Load all tables into Postgres**

```
python tools/load_to_postgres.py
```

Expected (approx):
```
postal_centroids:  XXXX rows loaded
poi_points:        XXXXX rows loaded
transit_stops:     XXXX rows loaded
crime_stats:       XXX rows loaded
```

If `.tmp/osm_chunk_*.json`, `.tmp/transit_stops.csv`, or `.tmp/crime_stats.csv` are missing, run the respective fetch scripts first:
```
python tools/fetch_osm_pois.py
python tools/fetch_statscan_crime.py
python tools/fetch_gtfs_transit.py
```

- [ ] **Step 5: Run the scoring job**

```
python tools/score_fsa.py
```

This will take longer than before — each postal code is scored individually (10 spatial queries each). For BC this could be 5,000–15,000 postal codes; expect 10–30 minutes with `SEMAPHORE_SIZE=10`. Watch for:
```
Scoring XXXX postal codes...
Scored XXXX postal codes, writing to fsa_scores...
fsa_scores updated. XXXX rows written.
```

- [ ] **Step 6: Smoke test the API**

Start the API server:
```
cd api && uvicorn main:app --reload
```

Test `/api/scan` with two postal codes in the same FSA — they should now return **different** scores:
```
curl "http://localhost:8000/api/scan?postal=V5C0L5&persona=solo"
curl "http://localhost:8000/api/scan?postal=V5C4R4&persona=solo"
```
Expected: `overall_score` values differ between the two responses.

Test `/api/picks` — `postal_prefix` should now show full 6-char codes:
```
curl "http://localhost:8000/api/picks?city=burnaby&persona=solo"
```
Expected: `"postal_prefix": "V5C0L5"` style values (not `"V5C"`).

- [ ] **Step 7: Final commit**

```bash
git add .
git commit -m "feat: full postal code precision — DB reset, ETL re-run, fsa_scores at postal level"
```

---

## Spec Coverage Check

| Requirement | Covered by |
|---|---|
| Use `data/CanadianPostalCodes202403.csv` for coordinates | Task 1 |
| Strip space from postal codes before DB insert | Task 1 (`raw_code.replace(" ", "")`) |
| Full postal code precision in all scores | Tasks 2, 3 |
| Different scores for V5C0L5 vs V5C4R4 | Tasks 1–3 + Task 7 smoke test |
| DB reset | Task 7 steps 1–2 |
| ETL re-run | Task 7 steps 3–5 |
| `/api/picks` returns full postal codes | Task 5 |
| `/api/scan` geocoding fallback uses full postal | Task 6 |
