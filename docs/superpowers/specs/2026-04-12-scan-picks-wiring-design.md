# Design: Wire /api/scan and /api/picks to Database

**Date:** 2026-04-12
**Branch:** feat/etl-pipeline
**Status:** Approved

---

## Context

The ETL pipeline (5 tools) is complete and populates four tables: `postal_centroids`, `poi_points`, `transit_stops`, `crime_stats`. The API endpoints `/api/scan` and `/api/picks` currently return 503 — the DB query code is written but commented out. The scoring engine and weights are fully implemented. This spec covers wiring both endpoints for production deployment.

---

## Decision: Pre-computed `fsa_scores` Table (Approach C Hybrid)

`/api/picks` ranks FSAs by persona score. With ~25 FSAs per city and 10 spatial queries per FSA, computing on-the-fly per request would cost ~250 DB queries under concurrent load. Pre-computing scores at ETL time makes picks a single indexed `SELECT`.

`/api/scan` cannot be pre-computed (user-supplied postal code), but results are deterministic per FSA+persona pair and change only when ETL runs. An in-memory FSA-level cache with 24h TTL handles this with no external dependency.

---

## Schema Change

Add `fsa_scores` table to `schema.sql`:

```sql
CREATE TABLE IF NOT EXISTS fsa_scores (
    fsa              VARCHAR(3)   NOT NULL PRIMARY KEY,
    city             VARCHAR(100),
    lat              FLOAT        NOT NULL,
    lng              FLOAT        NOT NULL,
    transit_score    INT NOT NULL,
    groceries_score  INT NOT NULL,
    dining_score     INT NOT NULL,
    nightlife_score  INT NOT NULL,
    schools_score    INT NOT NULL,
    childcare_score  INT NOT NULL,
    health_score     INT NOT NULL,
    recreation_score INT NOT NULL,
    parks_score      INT NOT NULL,
    safety_score     INT NOT NULL,
    solo_score       INT NOT NULL,
    family_score     INT NOT NULL,
    couple_score     INT NOT NULL,
    retiree_score    INT NOT NULL,
    overall_score    INT NOT NULL,
    computed_at      TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_solo    ON fsa_scores(city, solo_score DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_family  ON fsa_scores(city, family_score DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_couple  ON fsa_scores(city, couple_score DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_retiree ON fsa_scores(city, retiree_score DESC);
```

Explicit score columns (not JSONB) so each persona sort uses a dedicated index — picks is a single index scan at any scale.

---

## New ETL Script: `tools/score_fsa.py`

Runs as step 6 (final) in the ETL sequence, after all four tables are populated.

**What it does:**
1. Reads all distinct FSAs from `postal_centroids` (lat, lng, city)
2. For each FSA, runs 10 queries concurrently via `asyncio.gather`:
   - `count_transit_stops` (radius 500m)
   - `count_pois_in_radius` for each of 8 POI categories
   - `get_crime_rate`
3. Converts raw counts to 0–100 scores using the same logic as `api/scoring/engine.py`
4. Computes all four persona weighted scores + overall score
5. Bulk-inserts all rows into `fsa_scores` in a single TRUNCATE+INSERT transaction

**Concurrency model:** `asyncio.Semaphore(10)` — scores up to 10 FSAs concurrently. At ~195 FSAs this completes in seconds without saturating the connection pool.

**Weights and thresholds:** Copied inline into `score_fsa.py` — keeps ETL self-contained, no imports from `api/` package.

**Updated ETL run order:**
1. `fetch_osm_pois.py`
2. `fetch_gtfs_transit.py`
3. `fetch_statscan_crime.py`
4. `load_postal_centroids.py`
5. `load_to_postgres.py`
6. `score_fsa.py` ← new

---

## API Changes

### `api/db/queries.py`

Add two functions:

**`get_all_category_scores(conn, lat, lng, fsa) -> dict`**
Runs all 10 scoring queries concurrently via `asyncio.gather`. Returns a dict of raw counts/rates:
```python
{"transit": int, "groceries": int, ..., "safety": float}
```
Used by both `score_fsa.py` (ETL) and `/api/scan`.

**`get_fsa_scores_by_city(conn, city, persona, limit=5) -> list[dict]`**
```sql
SELECT * FROM fsa_scores
WHERE city = $1
ORDER BY {persona}_score DESC
LIMIT $2
```
Persona column validated against a whitelist before use in f-string. Returns top N FSA score rows.

### `api/routers/scan.py`

Replace 503 stub with:
1. Centroid lookup via `get_postal_centroid` → 404 if not found
2. `get_all_category_scores` (concurrent, single DB roundtrip batch)
3. Scoring engine: `raw_score`, `invert_crime_score`, `compute_overall`, `generate_verdict`
4. Build and return `ScanResponse`

**FSA-level in-memory cache:**
```python
_cache: dict[str, tuple[ScanResponse, float]] = {}
CACHE_TTL = 86400  # 24h
```
Cache key: `f"{fsa}:{persona}"`. Max ~780 entries (195 FSAs × 4 personas). Process-local, resets on deploy (acceptable — deploys coincide with ETL runs).

### `api/routers/picks.py`

Replace 503 stub with:
1. Validate persona and city slug
2. Map city slug to display name (e.g. `"north-vancouver"` → `"North Vancouver"`)
3. Call `get_fsa_scores_by_city(conn, city_name, persona, limit=5)`
4. Derive `neighbourhood` as `f"{city_title} · {fsa}"`
5. Derive `tags` from top 3 category scores ≥ 65:
   ```python
   TAG_LABELS = {
       "transit": "Great transit", "groceries": "Walkable errands",
       "dining": "Dining scene", "nightlife": "Nightlife", "schools": "Good schools",
       "childcare": "Family-friendly", "health": "Health access",
       "recreation": "Active lifestyle", "parks": "Green space", "safety": "Safe area"
   }
   ```
6. Return ranked `list[PickItem]`

---

## Files Changed

| File | Change |
|---|---|
| `schema.sql` | Add `fsa_scores` table + 4 indexes |
| `tools/score_fsa.py` | New ETL script (step 6) |
| `tools/requirements.txt` | Add `asyncpg` |
| `api/db/queries.py` | Add `get_all_category_scores`, `get_fsa_scores_by_city` |
| `api/routers/scan.py` | Wire DB queries + in-memory cache, remove 503 |
| `api/routers/picks.py` | Wire DB query, derive neighbourhood + tags, remove 503 |

---

## Out of Scope

- Redis or shared cache (in-memory is sufficient for v1)
- Pre-computing `/api/scan` responses (not possible, user-supplied input)
- Backlog items (run manifests, anomaly detection, orchestration script)
