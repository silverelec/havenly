# ETL Improvement Backlog

Items deferred from v1. Revisit before production deployment.
Sourced from design review on 2026-04-05.

---

## Must Fix Before Production

These items represent real risk in a production environment. Do them before scheduling automated monthly runs or exposing the pipeline to real traffic.

### 1. Introduce run_id and execution manifest
Every ETL run should write a manifest file (or a DB record) with:
`run_id`, `started_at`, `completed_at`, `status`, source versions (GTFS release date, StatCan year), row counts per table, checksums of `.tmp/` files.
Without this, there is no way to audit what data is currently in the DB or diagnose a failed run after the fact.

### 2. Run-specific output folders
Currently all scripts write to `.tmp/` and a re-run overwrites previous outputs.
Move to `.tmp/runs/{run_id}/` so partial reruns do not mix artifacts from different runs.
This also enables keeping the last successful run as a fallback.

### 3. Decide and enforce the consistency model
Currently `postal_centroids` and `crime_stats` use upsert (table-by-table freshness), while `poi_points` and `transit_stops` are replaced atomically per table. A failed run can leave the DB in a mixed-version state (e.g., new POIs with old transit stops).
Decision needed: is table-by-table freshness acceptable, or must all four tables reflect the same ETL run? If the latter, all four loads must be wrapped in a single coordinating transaction or promotion step.

### 4. Add anomaly detection against previous runs
After each load, compare row counts against the previous run manifest.
A drop of >20% in any table should abort the load and alert, not silently succeed with stale data.

### 5. Clarify which failures abort the pipeline vs. are skippable
Currently: a failed OSM chunk is skipped (warning), a failed StatCan download exits with code 1.
Define explicit policy: if N OSM chunks fail, abort? If GTFS feed is stale (older than 90 days), warn or abort?

### 6. Add formal pre-load validation
Before `load_to_postgres.py` touches the DB, validate:
- Required fields not null (fsa, lat, lng, category)
- Coordinate ranges (BC: lat 48–60, lng -140 to -114)
- Category values in allowed set
- No duplicate stop_ids or POI coordinates
Reject and exit rather than loading bad data.

### 7. Store source provenance on crime_stats
The StatCan CSV has a release date and a `REF_DATE` year. Store these alongside the data so it's clear which StatCan release is loaded. The current schema has no `source_release` or `downloaded_at` field on `crime_stats`.

---

## Should Fix (Quality / Maintainability)

These won't break anything in v1 but will become pain points at scale or when handing off.

### 8. Add a single orchestration script
Replace the manual "run scripts in this order" instruction with an `etl_run.py` (or shell script) that runs all five scripts in sequence, fails fast on error, and prints a summary. Eliminates human error in run order.

### 9. Replace hardcoded FSA-to-city mapping with spatial join
`load_postal_centroids.py` uses a hardcoded `FSA_TO_CITY` dict covering major BC cities only. Unmapped FSAs get `city=None`.
**Better approach:** Spatial join the FSA centroids against [BC Municipal Boundaries from DataBC](https://catalogue.data.gov.bc.ca/dataset/municipalities-legally-defined-administrative-areas-of-bc). This gives 100% BC coverage with no manual maintenance.

### 10. Replace CMA-to-FSA crime mapping with spatial join
`fetch_statscan_crime.py` uses a hardcoded 2-char FSA-prefix → CMA name mapping.
**Better approach:** Download [StatCan CMA boundary files](https://www12.statcan.gc.ca/census-recensement/2021/geo/sip-pis/boundary-limites/index2021-eng.cfm?year=21), spatial-join each BC FSA centroid to the CMA it falls within, and use that mapping instead. Handles boundary cases (V2 covers both Abbotsford and Kelowna areas) correctly.

### 11. Replace filename-based GTFS feed identity with stable identifier
`fetch_gtfs_transit.py` prefixes stop IDs with the zip filename (`google_transit_12345_stop`). If the filename changes between releases, stop IDs change and historical comparisons break.
**Better approach:** Use the `agency_id` from `agency.txt`, or compute a hash of the feed metadata.

### 12. Improve OSM retry: exponential backoff + jitter
Current retry is one fixed 30-second wait. Under sustained Overpass load, this creates a thundering-herd pattern.
Replace with: `wait = min(300, base * 2^attempt) + random.uniform(0, 10)`.
Add configurable `MAX_RETRIES` (default 3).

### 13. Add structured logging with run_id context
Once run_id exists (item 1), inject it into every log line: `[run_id=abc123]`.
Use Python `logging.LoggerAdapter` to attach the run_id without changing every log call site.

### 14. Clarify and document the GTFS route_type minimum rule
Taking `min(route_type)` per stop means a stop served by both bus and SkyTrain gets classified as SkyTrain. This is intentional (highest-quality service wins). Document it explicitly in the script and consider whether the scoring engine should also receive all served modes, not just the minimum.

### 15. Define DDL for functional index on fsa
`api/db/queries.py` now queries `WHERE fsa = LEFT($1, 3)`. The `fsa` column has its own index, so this is already covered. Verify `EXPLAIN ANALYZE` confirms index use on the production dataset.

### 16. Specify the poipoints TRUNCATE+INSERT transaction behaviour for ops
The `load_to_postgres.py` comments explain the MVCC guarantee, but runbook documentation should also note: if a load is interrupted mid-INSERT, the transaction rolls back and the old data remains intact. Add this to the Monthly Refresh runbook.

---

## Nice to Have (Post-v1 Polish)

These are genuine improvements that don't affect correctness or reliability for v1.

### 17. Centralize config
Chunk definitions, retry limits, sleep durations, file paths, and API URLs are currently hardcoded in each script.
Extract to a shared `tools/config.py` so operational changes (e.g., adding a new OSM chunk) don't require editing multiple scripts.

### 18. Shared helper modules
Create `tools/helpers/http.py` (retry logic), `tools/helpers/files.py` (atomic write), `tools/helpers/db.py` (bulk load utilities). Removes ~50 lines of duplication across scripts.

### 19. COPY instead of INSERT for bulk loads
`psycopg2.copy_expert()` with a CSV buffer is 10–50x faster than row-by-row INSERT for poi_points (100k+ rows). For v1 the current speed (~2–5 min) is acceptable, but this becomes relevant if OSM coverage expands or the monthly window tightens.

### 20. Expand OSM fetch to include Ways (polygons)
Current Overpass query fetches `node` elements only, missing large features represented as Ways (parks, hospitals, supermarkets with parking lots). Add `way["amenity"~"..."]` to the Overpass query and compute centroids from the Way's bounding box center. This increases POI count, especially for parks and hospitals.

### 21. Reassess FSA centroid accuracy for scoring
The scoring engine uses FSA centroids as the "location" of a postal code. The centroid of an FSA polygon can be several km from the actual postal code if the FSA is large (e.g., V0N covers a huge rural area). For high-density urban FSAs this is fine (<500m error). For rural FSAs it may be misleading. Consider flagging large-area FSAs in the response.

### 22. Separate ETL config from API config
The `tools/.env` / `.env` currently shares `DATABASE_URL` with the API. As the ETL grows, it will need its own config (chunk counts, retry settings, source URLs). Keep `DATABASE_URL` shared but give ETL its own config file (`tools/etl.config.toml` or similar).

### 23. Store source provenance on poi_points and transit_stops
`poi_points` has a `last_updated` date column. Consider adding a `source_run_id` field once run manifests exist (item 1), making it possible to audit which ETL run produced the current data without checking git history.
