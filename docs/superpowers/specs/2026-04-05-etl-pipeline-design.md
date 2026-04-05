# Havenly ETL Pipeline — Design Spec

**Date:** 2026-04-05
**Status:** Approved
**Scope:** Populate 4 PostGIS tables from open-source BC data sources

---

## 1. Overview

Two-phase pipeline with checkpointing. Phase 1 fetches raw data to `.tmp/`. Phase 2 upserts `.tmp/` files into PostgreSQL. OSM fetch is chunked into 8 BC geographic sub-regions — each chunk saves independently so a failed run resumes where it left off.

---

## 2. Scripts

All scripts live in `tools/`. Run in order listed below.

| Order | Script | Input | Output |
|---|---|---|---|
| 1 | `load_postal_centroids.py` | `lfsa000b21a_e.zip` (project root) | `.tmp/postal_centroids.csv` |
| 2 | `fetch_osm_pois.py` | Overpass API (HTTP) | `.tmp/osm_chunk_1.json` … `osm_chunk_8.json` |
| 3 | `fetch_gtfs_transit.py` | GTFS zips in `data/gtfs/` | `.tmp/transit_stops.csv` |
| 4 | `fetch_statscan_crime.py` | StatCan Web Data Service API | `.tmp/crime_stats.csv` |
| 5 | `load_to_postgres.py` | All `.tmp/` files | 4 DB tables (upsert) |

---

## 3. Script Specifications

### 3.1 `load_postal_centroids.py`

**Input:** `lfsa000b21a_e.zip` at project root (StatCan FSA cartographic boundary, 2021)

**Logic:**
1. Load shapefile from zip using `geopandas` (no manual unzip required)
2. Filter to BC only: `PRUID == '59'`
3. Reproject from `NAD83_Statistics_Canada_Lambert` to `EPSG:4326` (WGS84)
4. Compute polygon centroid → extract `lat`, `lng`
5. Extract FSA code from `CFSAUID` field
6. Map FSA → city via hardcoded dict for major BC FSAs (V6B→Vancouver, V8V→Victoria, V5J→Burnaby, etc.); unmapped FSAs get `city=None`
7. Output columns: `postal_code, fsa, lat, lng, city` (postal_code = fsa, 3 chars)

**Output:** `.tmp/postal_centroids.csv`

**Note:** The `postal_centroids` table stores FSA codes as `postal_code` (3 chars). The API query in `db/queries.py` must match on `LEFT(input, 3)` when exact match fails. This is a v1 approximation — FSA centroid is within ~1km of any postal code in that FSA, well within scoring radii.

---

### 3.2 `fetch_osm_pois.py`

**Input:** Overpass API (`https://overpass-api.de/api/interpreter`)

**BC Bounding Boxes (8 chunks):**
```python
CHUNKS = {
    1: {"name": "Lower Mainland",        "bbox": (48.80, -123.50, 49.50, -121.80)},
    2: {"name": "Vancouver Island South", "bbox": (48.30, -124.10, 49.10, -123.20)},
    3: {"name": "Vancouver Island North", "bbox": (49.10, -126.50, 50.70, -124.50)},
    4: {"name": "Okanagan",              "bbox": (49.00, -119.80, 50.50, -118.50)},
    5: {"name": "Kootenays",             "bbox": (49.00, -118.50, 51.00, -115.50)},
    6: {"name": "Thompson / Cariboo",    "bbox": (50.50, -122.00, 52.50, -119.00)},
    7: {"name": "Prince George / North", "bbox": (52.50, -124.00, 56.00, -119.00)},
    8: {"name": "Northwest BC",          "bbox": (54.00, -130.00, 56.00, -127.00)},
}
```

**OSM Tag → Havenly Category mapping:**
```python
TAG_TO_CATEGORY = {
    "supermarket":       "groceries",
    "convenience":       "groceries",
    "pharmacy":          "groceries",
    "restaurant":        "dining",
    "cafe":              "dining",
    "fast_food":         "dining",
    "bar":               "nightlife",
    "nightclub":         "nightlife",
    "cinema":            "nightlife",
    "theatre":           "nightlife",
    "school":            "schools",
    "childcare":         "childcare",
    "kindergarten":      "childcare",
    "hospital":          "health",
    "clinic":            "health",
    "doctors":           "health",
    "dentist":           "health",
    "fitness_centre":    "recreation",
    "community_centre":  "recreation",
    "library":           "recreation",
    "sports_centre":     "recreation",
    "park":              "parks",
    "nature_reserve":    "parks",
    "dog_park":          "parks",
}
```

**Checkpointing:** If `.tmp/osm_chunk_N.json` already exists, skip that chunk. Delete chunk files to force re-fetch.

**Rate limiting:** 2-second sleep between chunks. If Overpass returns HTTP error or timeout: retry once after 30 seconds. If retry fails: log warning, do not write chunk file (so next run retries), continue to next chunk.

**Output per chunk:** `.tmp/osm_chunk_N.json` — list of objects:
```json
[{"name": "Tim Hortons", "category": "dining", "lat": 49.28, "lng": -123.12}, ...]
```

---

### 3.3 `fetch_gtfs_transit.py`

**Input:** Any `.zip` files in `data/gtfs/` folder (TransLink and/or BC Transit GTFS)

**Setup required:** User downloads GTFS zips from transit agencies and places in `data/gtfs/`. Filenames don't matter — script scans folder for all `.zip` files.

**Logic:**
1. For each `.zip` in `data/gtfs/`:
   - Parse `stops.txt` → stop_id, stop_name, stop_lat, stop_lon
   - Parse `routes.txt` → route_id, route_type
   - Parse `trips.txt` → trip_id, route_id
   - Parse `stop_times.txt` → trip_id, stop_id (read in chunks — this file can be 100MB+ in large feeds)
   - Join to resolve each stop's route_type (take the minimum route_type per stop — SkyTrain=1 wins over bus=3)
2. Deduplicate stop_id across feeds (GTFS from different agencies may share stop IDs — prefix with source filename)

**Output columns:** `stop_id, stop_name, route_type, lat, lng`
**Output:** `.tmp/transit_stops.csv`

---

### 3.4 `fetch_statscan_crime.py`

**Input:** StatCan Web Data Service — Table 35-10-0177-01

**API endpoint pattern:**
```
GET https://www150.statcan.gc.ca/t1/tbl1/en/dtbl/35-10-0177-01/dataTable/
```
> **Implementation note:** The exact StatCan WDS endpoint structure must be verified against their API documentation during implementation. The table ID `35-10-0177-01` is confirmed; the path format above is approximate.

**Logic:**
1. Fetch the table metadata to get latest available year
2. Fetch data rows, filter to BC FSAs (geography codes starting with `V`)
3. Extract: FSA code, incident type, rate per 100,000, year
4. Normalise incident type strings to lowercase snake_case

**Output columns:** `fsa, incident_type, rate_per_100k, year`
**Output:** `.tmp/crime_stats.csv`

**Error handling:** If API returns non-200, print clear error message with status code and exit with code 1.

---

### 3.5 `load_to_postgres.py`

**Input:** All `.tmp/` CSV files + `api/.env` for `DATABASE_URL`

**Logic per table:**
- `postal_centroids`: `INSERT ... ON CONFLICT (postal_code) DO UPDATE SET lat=..., lng=..., city=...`
- `poi_points`: Load into a temporary staging table first, then `ALTER TABLE` swap with the live table. This ensures the live table is never empty if the load fails partway through.
- `transit_stops`: `INSERT ... ON CONFLICT (stop_id) DO UPDATE SET ...`
- `crime_stats`: `INSERT ... ON CONFLICT (fsa, incident_type, year) DO UPDATE SET rate_per_100k=...`

**PostGIS geometry:** For `poi_points` and `transit_stops`, compute `geom` column on insert:
```sql
ST_SetSRID(ST_MakePoint(lng, lat), 4326)
```

**Transaction scope:** Each table load runs in its own transaction. A failed table load does not roll back already-loaded tables.

**Output:** Prints row counts after each table:
```
postal_centroids: 284 rows loaded
poi_points:       127,843 rows loaded
transit_stops:    12,441 rows loaded
crime_stats:      1,820 rows loaded
```

---

## 4. Directory Layout

```
tools/
  load_postal_centroids.py
  fetch_osm_pois.py
  fetch_gtfs_transit.py
  fetch_statscan_crime.py
  load_to_postgres.py
  requirements.txt

data/
  gtfs/
    <translink-gtfs>.zip      ← you drop these here
    <bctransit-gtfs>.zip

.tmp/                         ← gitignored, regenerated each run
  postal_centroids.csv
  osm_chunk_1.json
  osm_chunk_2.json
  ...
  osm_chunk_8.json
  transit_stops.csv
  crime_stats.csv
```

---

## 5. Dependencies (`tools/requirements.txt`)

```
geopandas       # FSA shapefile reading + Lambert→WGS84 reprojection
requests        # Overpass API + StatCan API HTTP calls
psycopg2-binary # PostgreSQL connection for load_to_postgres.py
```

`geopandas` brings in `pyproj`, `shapely`, and `fiona` as transitive dependencies.

Separate venv from `api/`. Install with:
```bash
cd tools
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

---

## 6. Monthly Refresh Run Order

```bash
cd tools
.venv\Scripts\activate
python load_postal_centroids.py    # ~5 sec
python fetch_osm_pois.py           # ~20-40 min (resumable per chunk)
python fetch_gtfs_transit.py       # ~30 sec
python fetch_statscan_crime.py     # ~10 sec
python load_to_postgres.py         # ~2-5 min
```

To force a full OSM re-fetch: `del .tmp\osm_chunk_*.json` before running.

---

## 7. API Query Compatibility

The existing `db/queries.py` queries `postal_centroids` by exact `postal_code`. Since we store 3-char FSA codes, the `get_postal_centroid()` function needs updating:

```python
# Current (exact match):
"SELECT lat, lng, city FROM postal_centroids WHERE postal_code = $1"

# Updated (FSA fallback):
"SELECT lat, lng, city FROM postal_centroids WHERE postal_code = LEFT($1, 3)"
```

This is a one-line change in `api/db/queries.py` made during implementation.

---

*Spec approved: 2026-04-05*
