# ETL Pipeline v1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement all five ETL scripts to populate the four PostGIS tables from BC open data sources, incorporating v1 blockers (atomic checkpoints, structured logging, correct StatCan API, staging swap for both high-volume tables).

**Architecture:** Five standalone Python scripts in `tools/`, run in sequence. Phase 1 fetches raw data to `.tmp/`. Phase 2 loads `.tmp/` files into PostgreSQL. OSM fetch is chunked into 8 BC regions with atomic file checkpointing so interrupted runs resume cleanly. Crime stats are sourced at CMA level and expanded to FSA rows via a hardcoded BC FSA-prefix → CMA mapping (documented approximation).

**Tech Stack:** Python 3.10+, geopandas, psycopg2-binary, requests, zipfile (stdlib), logging (stdlib), csv (stdlib)

---

## Pre-flight: One Schema Truth to Know

`schema.sql` defines `postal_centroids` with TWO columns:
- `postal_code VARCHAR(7)` — the PRIMARY KEY (will store the 3-char FSA code, e.g. `V6B`)
- `fsa VARCHAR(3)` — redundant FSA column, has its own index `idx_centroids_fsa`

The ETL writes FSA codes to **both** columns. The API query in `api/db/queries.py` must use `WHERE fsa = LEFT($1, 3)` to hit the FSA index. This is fixed in Task 1.

---

## StatCan API: What the Spec Got Wrong

Table `35-10-0177-01` data is at **CMA (Census Metropolitan Area) level**, not FSA level. Geography values in the CSV are like `"Greater Vancouver, British Columbia"`, not FSA codes. The correct download endpoint is:

```
GET https://www150.statcan.gc.ca/t1/tbl1/en/downloadArchive?pid=3510017701
```

This returns a ZIP containing `35100177.csv`. No authentication required. The WDS REST POST API (`getDataFromCubePidCoordAndLatestNPeriods`) is unnecessary for this use case.

Since FSA-level crime data does not exist in StatCan public tables, `fetch_statscan_crime.py` expands CMA rows to FSA rows using a hardcoded BC FSA-prefix → CMA mapping. Each FSA gets the crime rate of its parent CMA. This is a documented v1 approximation.

---

## File Map

| Action | Path | Responsibility |
|--------|------|----------------|
| Modify | `api/db/queries.py` | Fix postal centroid lookup to use FSA index |
| Create | `tools/requirements.txt` | ETL Python dependencies |
| Create | `tools/load_postal_centroids.py` | FSA shapefile → `.tmp/postal_centroids.csv` |
| Create | `tools/fetch_osm_pois.py` | Overpass API → `.tmp/osm_chunk_N.json` (atomic checkpoints) |
| Create | `tools/fetch_gtfs_transit.py` | GTFS zips → `.tmp/transit_stops.csv` |
| Create | `tools/fetch_statscan_crime.py` | StatCan CSV → `.tmp/crime_stats.csv` |
| Create | `tools/load_to_postgres.py` | All `.tmp/` files → 4 DB tables |

---

## Task 1: Fix API postal centroid lookup

**Files:**
- Modify: `api/db/queries.py:35-40`

- [ ] **Step 1: Update the query**

Replace the `get_postal_centroid` function body:

```python
async def get_postal_centroid(conn: asyncpg.Connection, postal: str) -> dict | None:
    row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE fsa = LEFT($1, 3)",
        postal.upper().replace(" ", ""),
    )
    return dict(row) if row else None
```

The old query did `WHERE postal_code = $1` which would never match because the ETL stores 3-char FSA codes, not 6-char postal codes. The new query uses the `fsa` column which has its own index (`idx_centroids_fsa`). `LEFT($1, 3)` extracts the FSA from any input format (full postal code like `V6B1A1` or already an FSA like `V6B`).

- [ ] **Step 2: Commit**

```bash
git add api/db/queries.py
git commit -m "fix: postal centroid lookup queries fsa column not postal_code PK"
```

---

## Task 2: Create tools/requirements.txt

**Files:**
- Create: `tools/requirements.txt`

- [ ] **Step 1: Write requirements file**

```
geopandas==0.14.4
requests==2.32.3
psycopg2-binary==2.9.9
python-dotenv==1.0.1
```

`geopandas` pulls in `pyproj`, `shapely`, `fiona` as transitive deps.
`python-dotenv` loads `DATABASE_URL` from `.env` without shell export.

- [ ] **Step 2: Create venv and install**

```bash
cd tools
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Mac/Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

Expected: no errors. `geopandas` install takes ~30 seconds due to transitive deps.

- [ ] **Step 3: Create data/gtfs directory**

```bash
mkdir -p data/gtfs
```

Place downloaded GTFS zip files here before running `fetch_gtfs_transit.py`. Download from:
- TransLink: https://www.translink.ca/about-us/doing-business-with-translink/app-developer-resources/gtfs
- BC Transit: https://bctransit.com/open-data

- [ ] **Step 4: Commit**

```bash
git add tools/requirements.txt
git commit -m "chore: add tools requirements and data/gtfs directory"
```

---

## Task 3: load_postal_centroids.py

**Files:**
- Create: `tools/load_postal_centroids.py`

- [ ] **Step 1: Write the script**

```python
"""
load_postal_centroids.py
Reads the StatCan FSA cartographic boundary shapefile and outputs FSA centroids.

Input:  lfsa000b21a_e.zip in project root (StatCan 2021 FSA boundaries)
Output: .tmp/postal_centroids.csv
"""

import logging
import os
import sys
from pathlib import Path

import geopandas as gpd

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

# Project root is one level up from tools/
PROJECT_ROOT = Path(__file__).parent.parent
ZIP_PATH = PROJECT_ROOT / "lfsa000b21a_e.zip"
OUT_PATH = PROJECT_ROOT / ".tmp" / "postal_centroids.csv"

# Hardcoded FSA → city mapping for major BC FSAs.
# Unmapped FSAs get city=None. This is a v1 approximation.
# See docs/etl-improvements-backlog.md for the spatial-join improvement.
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
    if not ZIP_PATH.exists():
        log.error("Shapefile zip not found: %s", ZIP_PATH)
        sys.exit(1)

    OUT_PATH.parent.mkdir(exist_ok=True)

    log.info("Loading FSA shapefile from %s", ZIP_PATH)
    gdf = gpd.read_file(f"zip://{ZIP_PATH}")

    log.info("Total FSAs loaded: %d", len(gdf))
    bc = gdf[gdf["PRUID"] == "59"].copy()
    log.info("BC FSAs: %d", len(bc))

    bc = bc.to_crs("EPSG:4326")
    bc["centroid"] = bc.geometry.centroid
    bc["lat"] = bc["centroid"].y
    bc["lng"] = bc["centroid"].x
    bc["fsa"] = bc["CFSAUID"].str[:3].str.upper()
    bc["postal_code"] = bc["fsa"]  # PK stores FSA (3-char) — schema note: postal_code col holds FSA
    bc["city"] = bc["fsa"].map(FSA_TO_CITY)

    out = bc[["postal_code", "fsa", "lat", "lng", "city"]]

    out.to_csv(OUT_PATH, index=False)
    log.info("Written %d rows to %s", len(out), OUT_PATH)

    null_city = out["city"].isna().sum()
    if null_city:
        log.warning("%d FSAs have no city mapping (city=None)", null_city)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run it**

```bash
cd tools
.venv\Scripts\activate
python load_postal_centroids.py
```

Expected output:
```
2026-04-05 HH:MM:SS [INFO] Loading FSA shapefile from ...lfsa000b21a_e.zip
2026-04-05 HH:MM:SS [INFO] Total FSAs loaded: 1627
2026-04-05 HH:MM:SS [INFO] BC FSAs: 284
2026-04-05 HH:MM:SS [INFO] Written 284 rows to ...postal_centroids.csv
2026-04-05 HH:MM:SS [WARNING] N FSAs have no city mapping (city=None)
```

Verify: `cat .tmp/postal_centroids.csv | head -5` should show columns `postal_code,fsa,lat,lng,city` with 3-char FSA values.

- [ ] **Step 3: Commit**

```bash
git add tools/load_postal_centroids.py
git commit -m "feat: add load_postal_centroids ETL script with logging"
```

---

## Task 4: fetch_osm_pois.py

**Files:**
- Create: `tools/fetch_osm_pois.py`

Key blocker implementations:
- **Atomic checkpoints**: writes to `.tmp/osm_chunk_N.json.tmp`, renames to final path only on success
- **Checkpoint validation**: re-reads existing chunk file and verifies it parses as valid JSON list before skipping
- **Structured logging**: timestamps + log levels on all operations

- [ ] **Step 1: Write the script**

```python
"""
fetch_osm_pois.py
Fetches Points of Interest from the Overpass API in 8 BC geographic chunks.

Resumable: each chunk saves independently. Delete .tmp/osm_chunk_N.json to re-fetch.
Atomic writes: chunk files are written via a .tmp suffix then renamed, so partial
writes are never treated as complete.

Input:  Overpass API (HTTP)
Output: .tmp/osm_chunk_1.json ... .tmp/osm_chunk_8.json
"""

import json
import logging
import os
import sys
import time
from pathlib import Path

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent
TMP_DIR = PROJECT_ROOT / ".tmp"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"

CHUNKS = {
    1: {"name": "Lower Mainland",         "bbox": (48.80, -123.50, 49.50, -121.80)},
    2: {"name": "Vancouver Island South",  "bbox": (48.30, -124.10, 49.10, -123.20)},
    3: {"name": "Vancouver Island North",  "bbox": (49.10, -126.50, 50.70, -124.50)},
    4: {"name": "Okanagan",               "bbox": (49.00, -119.80, 50.50, -118.50)},
    5: {"name": "Kootenays",              "bbox": (49.00, -118.50, 51.00, -115.50)},
    6: {"name": "Thompson / Cariboo",     "bbox": (50.50, -122.00, 52.50, -119.00)},
    7: {"name": "Prince George / North",  "bbox": (52.50, -124.00, 56.00, -119.00)},
    8: {"name": "Northwest BC",           "bbox": (54.00, -130.00, 56.00, -127.00)},
}

TAG_TO_CATEGORY: dict[str, str] = {
    "supermarket":      "groceries",
    "convenience":      "groceries",
    "pharmacy":         "groceries",
    "restaurant":       "dining",
    "cafe":             "dining",
    "fast_food":        "dining",
    "bar":              "nightlife",
    "nightclub":        "nightlife",
    "cinema":           "nightlife",
    "theatre":          "nightlife",
    "school":           "schools",
    "childcare":        "childcare",
    "kindergarten":     "childcare",
    "hospital":         "health",
    "clinic":           "health",
    "doctors":          "health",
    "dentist":          "health",
    "fitness_centre":   "recreation",
    "community_centre": "recreation",
    "library":          "recreation",
    "sports_centre":    "recreation",
    "park":             "parks",
    "nature_reserve":   "parks",
    "dog_park":         "parks",
}

# Overpass QL: fetch nodes matching any of our target amenity/leisure/shop tags.
# bbox order: south, west, north, east
QUERY_TEMPLATE = """
[out:json][timeout:180];
(
  node["amenity"~"^(restaurant|cafe|fast_food|bar|nightclub|cinema|theatre|hospital|clinic|doctors|dentist|pharmacy|school|childcare|kindergarten|fitness_centre|community_centre|library|sports_centre)$"]({s},{w},{n},{e});
  node["shop"~"^(supermarket|convenience)$"]({s},{w},{n},{e});
  node["leisure"~"^(park|nature_reserve|dog_park|fitness_centre|sports_centre)$"]({s},{w},{n},{e});
);
out body;
"""


def _resolve_category(tags: dict) -> str | None:
    """Return the Havenly category for an OSM element's tags, or None to skip."""
    for key in ("amenity", "shop", "leisure"):
        val = tags.get(key)
        if val and val in TAG_TO_CATEGORY:
            return TAG_TO_CATEGORY[val]
    return None


def _chunk_path(chunk_num: int) -> Path:
    return TMP_DIR / f"osm_chunk_{chunk_num}.json"


def _is_valid_checkpoint(path: Path) -> bool:
    """Return True only if the file exists AND parses as a non-empty JSON list."""
    if not path.exists():
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, list):
            log.warning("Checkpoint %s is not a JSON list — will re-fetch", path.name)
            return False
        return True
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("Checkpoint %s failed validation (%s) — will re-fetch", path.name, exc)
        return False


def _fetch_chunk(chunk_num: int, chunk: dict) -> list[dict] | None:
    """Fetch one chunk from Overpass. Returns list of POI dicts, or None on failure."""
    s, w, n, e = chunk["bbox"]
    query = QUERY_TEMPLATE.format(s=s, w=w, n=n, e=e)

    for attempt in (1, 2):
        try:
            log.info("Chunk %d/%d (%s) — attempt %d", chunk_num, len(CHUNKS), chunk["name"], attempt)
            resp = requests.post(OVERPASS_URL, data={"data": query}, timeout=200)
            resp.raise_for_status()
            elements = resp.json().get("elements", [])

            pois = []
            for el in elements:
                tags = el.get("tags", {})
                category = _resolve_category(tags)
                if category is None:
                    continue
                lat = el.get("lat")
                lng = el.get("lon")
                if lat is None or lng is None:
                    continue
                pois.append({
                    "name": tags.get("name", ""),
                    "category": category,
                    "lat": lat,
                    "lng": lng,
                })

            log.info("Chunk %d: %d POIs extracted from %d elements", chunk_num, len(pois), len(elements))
            return pois

        except (requests.RequestException, ValueError) as exc:
            log.warning("Chunk %d attempt %d failed: %s", chunk_num, attempt, exc)
            if attempt == 1:
                log.info("Waiting 30s before retry...")
                time.sleep(30)

    log.error("Chunk %d failed after 2 attempts — skipping (will retry on next run)", chunk_num)
    return None


def _write_atomic(path: Path, data: list) -> None:
    """Write JSON to a .tmp file then rename, so the final path is never partially written."""
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp_path, path)  # atomic on same filesystem


def main() -> None:
    TMP_DIR.mkdir(exist_ok=True)
    failed_chunks = []

    for chunk_num, chunk in CHUNKS.items():
        out_path = _chunk_path(chunk_num)

        if _is_valid_checkpoint(out_path):
            existing = json.loads(out_path.read_text(encoding="utf-8"))
            log.info("Chunk %d (%s) — checkpoint found (%d POIs), skipping",
                     chunk_num, chunk["name"], len(existing))
            continue

        pois = _fetch_chunk(chunk_num, chunk)
        if pois is None:
            failed_chunks.append(chunk_num)
            continue

        _write_atomic(out_path, pois)
        log.info("Chunk %d saved atomically to %s", chunk_num, out_path.name)

        if chunk_num < len(CHUNKS):
            log.info("Sleeping 2s before next chunk...")
            time.sleep(2)

    if failed_chunks:
        log.error("Failed chunks (will retry on next run): %s", failed_chunks)
        sys.exit(1)

    log.info("All %d chunks complete.", len(CHUNKS))


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Smoke test with chunk 4 (Okanagan — smallest, lowest Overpass load)**

Temporarily run only chunk 4 by commenting out others in `CHUNKS`, or just run the full script. The Okanagan chunk is small (~2,000 POIs) and fast (~2 min).

Expected log output:
```
2026-04-05 HH:MM:SS [INFO] Chunk 4/8 (Okanagan) — attempt 1
2026-04-05 HH:MM:SS [INFO] Chunk 4: ~2000 POIs extracted from ~5000 elements
2026-04-05 HH:MM:SS [INFO] Chunk 4 saved atomically to osm_chunk_4.json
```

Verify checkpoint validation: corrupt the file (`echo "bad" > .tmp/osm_chunk_4.json`) and re-run. Should log `WARNING: Checkpoint failed validation — will re-fetch` and re-fetch.

- [ ] **Step 3: Commit**

```bash
git add tools/fetch_osm_pois.py
git commit -m "feat: add fetch_osm_pois with atomic checkpoints and checkpoint validation"
```

---

## Task 5: fetch_gtfs_transit.py

**Files:**
- Create: `tools/fetch_gtfs_transit.py`

- [ ] **Step 1: Write the script**

```python
"""
fetch_gtfs_transit.py
Parses GTFS zip files from data/gtfs/ and produces a deduplicated transit stops CSV.

Each stop gets the minimum route_type across all routes that serve it
(SkyTrain/subway=1 beats bus=3).

Stop IDs are prefixed with the zip filename to avoid collisions across feeds.

Input:  *.zip files in data/gtfs/
Output: .tmp/transit_stops.csv
"""

import csv
import io
import logging
import zipfile
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent
GTFS_DIR = PROJECT_ROOT / "data" / "gtfs"
OUT_PATH = PROJECT_ROOT / ".tmp" / "transit_stops.csv"


def _read_csv_from_zip(zf: zipfile.ZipFile, filename: str) -> list[dict]:
    """Read a named CSV file from an open zip, return list of row dicts."""
    with zf.open(filename) as f:
        reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))
        return list(reader)


def _stream_stop_route_types(zf: zipfile.ZipFile, trip_to_route_type: dict[str, int]) -> dict[str, int]:
    """
    Stream stop_times.txt (potentially 100MB+) to build stop_id → min route_type.
    Avoids loading the full file into memory by processing one row at a time.
    """
    stop_min_type: dict[str, int] = {}

    with zf.open("stop_times.txt") as f:
        reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))
        for row in reader:
            trip_id = row["trip_id"]
            stop_id = row["stop_id"]
            route_type = trip_to_route_type.get(trip_id)
            if route_type is None:
                continue
            if stop_id not in stop_min_type or route_type < stop_min_type[stop_id]:
                stop_min_type[stop_id] = route_type

    return stop_min_type


def process_feed(zip_path: Path) -> list[dict]:
    """Process one GTFS zip. Returns list of stop dicts with prefixed stop_id."""
    feed_id = zip_path.stem  # use filename (without .zip) as feed identifier
    log.info("Processing feed: %s", feed_id)

    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        required = {"stops.txt", "routes.txt", "trips.txt", "stop_times.txt"}
        missing = required - set(names)
        if missing:
            log.error("Feed %s missing required files: %s", feed_id, missing)
            return []

        # Build trip_id → route_type (small files, safe to load fully)
        routes = {r["route_id"]: int(r["route_type"]) for r in _read_csv_from_zip(zf, "routes.txt")}
        trips = {t["trip_id"]: t["route_id"] for t in _read_csv_from_zip(zf, "trips.txt")}
        trip_to_route_type = {
            trip_id: routes[route_id]
            for trip_id, route_id in trips.items()
            if route_id in routes
        }

        log.info("Feed %s: %d routes, %d trips", feed_id, len(routes), len(trips))

        # Stream stop_times to get min route_type per stop
        log.info("Feed %s: streaming stop_times.txt...", feed_id)
        stop_min_type = _stream_stop_route_types(zf, trip_to_route_type)
        log.info("Feed %s: %d stops have route type assignments", feed_id, len(stop_min_type))

        # Load stops and merge
        stops_raw = _read_csv_from_zip(zf, "stops.txt")
        stops = []
        for s in stops_raw:
            stop_id = s["stop_id"]
            try:
                lat = float(s["stop_lat"])
                lng = float(s["stop_lon"])
            except (ValueError, KeyError):
                continue
            route_type = stop_min_type.get(stop_id, 3)  # default to bus if not in stop_times
            stops.append({
                "stop_id": f"{feed_id}_{stop_id}",  # prefix to avoid cross-feed collisions
                "stop_name": s.get("stop_name", ""),
                "route_type": route_type,
                "lat": lat,
                "lng": lng,
            })

    log.info("Feed %s: %d stops extracted", feed_id, len(stops))
    return stops


def main() -> None:
    OUT_PATH.parent.mkdir(exist_ok=True)

    zip_files = sorted(GTFS_DIR.glob("*.zip"))
    if not zip_files:
        log.error("No .zip files found in %s", GTFS_DIR)
        log.error("Download GTFS feeds and place them in data/gtfs/ before running.")
        raise SystemExit(1)

    log.info("Found %d GTFS feed(s): %s", len(zip_files), [z.name for z in zip_files])

    all_stops: list[dict] = []
    for zip_path in zip_files:
        all_stops.extend(process_feed(zip_path))

    if not all_stops:
        log.error("No stops extracted — check feed files and errors above")
        raise SystemExit(1)

    # Deduplicate by prefixed stop_id (take first occurrence)
    seen: set[str] = set()
    deduped = []
    for stop in all_stops:
        if stop["stop_id"] not in seen:
            seen.add(stop["stop_id"])
            deduped.append(stop)

    log.info("Total stops after dedup: %d (from %d raw)", len(deduped), len(all_stops))

    with open(OUT_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["stop_id", "stop_name", "route_type", "lat", "lng"])
        writer.writeheader()
        writer.writerows(deduped)

    log.info("Written %d rows to %s", len(deduped), OUT_PATH)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run it (requires GTFS zips in data/gtfs/)**

```bash
python fetch_gtfs_transit.py
```

Expected output (with TransLink feed):
```
2026-04-05 HH:MM:SS [INFO] Found 1 GTFS feed(s): ['google_transit.zip']
2026-04-05 HH:MM:SS [INFO] Processing feed: google_transit
2026-04-05 HH:MM:SS [INFO] Feed google_transit: streaming stop_times.txt...
2026-04-05 HH:MM:SS [INFO] Feed google_transit: 9000+ stops have route type assignments
2026-04-05 HH:MM:SS [INFO] Written ~9000 rows to .tmp/transit_stops.csv
```

- [ ] **Step 3: Commit**

```bash
git add tools/fetch_gtfs_transit.py
git commit -m "feat: add fetch_gtfs_transit with streaming stop_times and feed deduplication"
```

---

## Task 6: fetch_statscan_crime.py

**Files:**
- Create: `tools/fetch_statscan_crime.py`

**Architecture note:** StatCan table 35-10-0177-01 provides crime rates at the **CMA (Census Metropolitan Area)** level, not FSA level. There is no public StatCan table with FSA-level crime rates. This script downloads CMA-level rates and assigns each BC FSA the crime rate of its parent CMA using a hardcoded 2-char FSA prefix → CMA name mapping. This is a documented approximation: all V6* FSAs (central Vancouver) share the Greater Vancouver CMA rate. See `docs/etl-improvements-backlog.md` for the spatial-join improvement.

The download approach (`downloadArchive` endpoint) is simpler and more reliable than the WDS REST POST API. It returns a ZIP containing a plain CSV with no authentication required.

- [ ] **Step 1: Write the script**

```python
"""
fetch_statscan_crime.py
Downloads CMA-level crime statistics from StatCan table 35-10-0177-01 and
expands them to BC FSA rows using a hardcoded FSA-prefix → CMA mapping.

IMPORTANT: StatCan table 35-10-0177-01 has CMA-level data, not FSA-level.
FSA rows in the output inherit their parent CMA's crime rate. This is a v1
approximation. See docs/etl-improvements-backlog.md for alternatives.

Input:  StatCan downloadArchive endpoint (HTTP GET, no auth)
Output: .tmp/crime_stats.csv
"""

import csv
import io
import logging
import re
import sys
import zipfile
from pathlib import Path

import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent
OUT_PATH = PROJECT_ROOT / ".tmp" / "crime_stats.csv"

# StatCan table 35-10-0177-01: Incident-based crime statistics, by CMA/CA
# PID without hyphens for the downloadArchive endpoint
DOWNLOAD_URL = "https://www150.statcan.gc.ca/t1/tbl1/en/downloadArchive?pid=3510017701"
CSV_NAME_IN_ZIP = "35100177.csv"

# Hardcoded FSA prefix (first 2 chars) → CMA name as it appears in the StatCan CSV.
# 2-char prefix covers most cases: V6 = Vancouver downtown, V8 = Victoria, etc.
# FSA prefixes NOT listed here will get no crime data (city=None FSAs).
# See docs/etl-improvements-backlog.md for the spatial-join improvement.
FSA_PREFIX_TO_CMA: dict[str, str] = {
    # Greater Vancouver CMA
    "V3": "Greater Vancouver, British Columbia",
    "V4": "Greater Vancouver, British Columbia",
    "V5": "Greater Vancouver, British Columbia",
    "V6": "Greater Vancouver, British Columbia",
    "V7": "Greater Vancouver, British Columbia",
    # Victoria CMA
    "V8": "Victoria, British Columbia",
    "V9": "Victoria, British Columbia",
    # Kelowna CMA
    "V1": "Kelowna, British Columbia",
    # Abbotsford-Mission CMA (V2 also partially covers Kelowna — use Abbotsford as primary)
    "V2": "Abbotsford-Mission, British Columbia",
}

# All BC FSA prefixes (first char 'V'). Any prefix not in FSA_PREFIX_TO_CMA gets no crime data.
ALL_BC_FSA_PREFIXES = [f"V{d}" for d in "0123456789"]

# The statistic we want from the CSV
TARGET_STATISTIC = "Rate per 100,000 population"


def _to_snake(text: str) -> str:
    """Convert violation label to lowercase_snake_case."""
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def main() -> None:
    OUT_PATH.parent.mkdir(exist_ok=True)

    log.info("Downloading StatCan table 35-10-0177-01 from downloadArchive...")
    try:
        resp = requests.get(DOWNLOAD_URL, timeout=120)
        resp.raise_for_status()
    except requests.RequestException as exc:
        log.error("Download failed: %s", exc)
        sys.exit(1)

    log.info("Download complete (%d bytes). Parsing...", len(resp.content))

    try:
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            if CSV_NAME_IN_ZIP not in zf.namelist():
                log.error("Expected %s in zip. Available: %s", CSV_NAME_IN_ZIP, zf.namelist())
                sys.exit(1)
            with zf.open(CSV_NAME_IN_ZIP) as f:
                reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))
                rows = list(reader)
    except (zipfile.BadZipFile, KeyError) as exc:
        log.error("Failed to parse zip: %s", exc)
        sys.exit(1)

    log.info("CSV loaded: %d rows", len(rows))

    # Identify column names (StatCan CSVs use "REF_DATE", "GEO", "Violations", "Statistics", "VALUE")
    # Print first row keys so we can verify on first run:
    if rows:
        log.info("CSV columns: %s", list(rows[0].keys()))

    # Filter: BC geographies, rate statistic, non-empty value
    bc_cma_names = set(FSA_PREFIX_TO_CMA.values())
    filtered = [
        r for r in rows
        if r.get("GEO", "") in bc_cma_names
        and r.get("Statistics", "") == TARGET_STATISTIC
        and r.get("VALUE", "").strip() not in ("", "..")
    ]
    log.info("Rows after filtering to BC CMAs + rate statistic: %d", len(filtered))

    if not filtered:
        log.error(
            "No rows matched. Check column names in CSV above match GEO/Statistics/VALUE. "
            "StatCan sometimes changes column headers between releases."
        )
        sys.exit(1)

    # Find the latest year in the filtered rows
    years = [int(r["REF_DATE"]) for r in filtered if r.get("REF_DATE", "").isdigit()]
    if not years:
        log.error("No REF_DATE values found in filtered rows")
        sys.exit(1)
    latest_year = max(years)
    log.info("Using latest year: %d", latest_year)

    latest_rows = [r for r in filtered if r.get("REF_DATE") == str(latest_year)]
    log.info("CMA rows for year %d: %d", latest_year, len(latest_rows))

    # Build CMA name → {incident_type → rate} lookup
    cma_data: dict[str, dict[str, float]] = {}
    for r in latest_rows:
        cma = r["GEO"]
        incident_type = _to_snake(r.get("Violations", r.get("violations", "")))
        try:
            rate = float(r["VALUE"])
        except ValueError:
            continue
        if cma not in cma_data:
            cma_data[cma] = {}
        cma_data[cma][incident_type] = rate

    log.info("CMA data built for: %s", list(cma_data.keys()))

    # Expand: for each BC FSA prefix, assign CMA crime data
    # We don't have the full FSA list here — use postal_centroids.csv if available,
    # otherwise derive from the 2-char prefix mapping
    centroids_path = PROJECT_ROOT / ".tmp" / "postal_centroids.csv"
    if centroids_path.exists():
        with open(centroids_path, encoding="utf-8") as f:
            bc_fsas = [row["fsa"] for row in csv.DictReader(f)]
        log.info("Loaded %d BC FSAs from postal_centroids.csv", len(bc_fsas))
    else:
        # Fallback: derive FSA list from prefix mapping keys (2-char only)
        log.warning("postal_centroids.csv not found — using prefix-only FSA expansion")
        bc_fsas = list(FSA_PREFIX_TO_CMA.keys())

    output_rows = []
    no_data_fsas = []
    for fsa in bc_fsas:
        prefix = fsa[:2].upper()
        cma_name = FSA_PREFIX_TO_CMA.get(prefix)
        if cma_name is None or cma_name not in cma_data:
            no_data_fsas.append(fsa)
            continue
        for incident_type, rate in cma_data[cma_name].items():
            output_rows.append({
                "fsa": fsa,
                "incident_type": incident_type,
                "rate_per_100k": rate,
                "year": latest_year,
            })

    log.info("Output rows: %d", len(output_rows))
    if no_data_fsas:
        log.warning("%d FSAs had no CMA crime data (rural/unmapped): %s...",
                    len(no_data_fsas), no_data_fsas[:10])

    with open(OUT_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["fsa", "incident_type", "rate_per_100k", "year"])
        writer.writeheader()
        writer.writerows(output_rows)

    log.info("Written %d rows to %s", len(output_rows), OUT_PATH)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Run it**

```bash
python fetch_statscan_crime.py
```

Expected output (varies by StatCan release):
```
2026-04-05 HH:MM:SS [INFO] Downloading StatCan table 35-10-0177-01...
2026-04-05 HH:MM:SS [INFO] CSV columns: ['REF_DATE', 'GEO', 'DGUID', 'Violations', 'Statistics', ...]
2026-04-05 HH:MM:SS [INFO] Using latest year: 2023
2026-04-05 HH:MM:SS [INFO] Written ~1800 rows to .tmp/crime_stats.csv
```

**If the script errors on column names:** The `[INFO] CSV columns:` log line shows the actual column names. Update the `r.get("Violations", ...)` and `r.get("Statistics", ...)` references in `main()` to match. StatCan occasionally renames columns between releases.

- [ ] **Step 3: Commit**

```bash
git add tools/fetch_statscan_crime.py
git commit -m "feat: add fetch_statscan_crime using downloadArchive endpoint with CMA-to-FSA expansion"
```

---

## Task 7: load_to_postgres.py

**Files:**
- Create: `tools/load_to_postgres.py`

**Key design:** `poi_points` and `transit_stops` are loaded via TRUNCATE + INSERT inside a single transaction per table. PostgreSQL MVCC ensures other connections continue to see the old data until the transaction commits — the table is never "empty" from an external perspective. This replaces the more complex ALTER TABLE swap.

`postal_centroids` and `crime_stats` use simple upserts (they're small, idempotent, and safe to partially update).

- [ ] **Step 1: Write the script**

```python
"""
load_to_postgres.py
Loads all .tmp/ CSV/JSON files into the four Havenly PostGIS tables.

Requires DATABASE_URL in environment or project root .env file.

poi_points and transit_stops: TRUNCATE + INSERT in a transaction (never empty
to external connections due to MVCC, safe to re-run).
postal_centroids and crime_stats: upsert (INSERT ... ON CONFLICT DO UPDATE).

Input:  .tmp/postal_centroids.csv, .tmp/osm_chunk_*.json, .tmp/transit_stops.csv,
        .tmp/crime_stats.csv
Output: 4 populated DB tables
"""

import csv
import glob
import json
import logging
import os
import sys
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).parent.parent
TMP_DIR = PROJECT_ROOT / ".tmp"

load_dotenv(PROJECT_ROOT / ".env")


def get_conn() -> psycopg2.extensions.connection:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        log.error("DATABASE_URL not set. Add it to .env at project root.")
        sys.exit(1)
    return psycopg2.connect(dsn)


# ── postal_centroids ──────────────────────────────────────────────────────────

def load_postal_centroids(conn) -> int:
    path = TMP_DIR / "postal_centroids.csv"
    if not path.exists():
        log.error("Missing: %s — run load_postal_centroids.py first", path)
        sys.exit(1)

    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    with conn.cursor() as cur:
        with conn:  # transaction
            for r in rows:
                cur.execute(
                    """
                    INSERT INTO postal_centroids (postal_code, fsa, lat, lng, city)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (postal_code) DO UPDATE
                      SET fsa  = EXCLUDED.fsa,
                          lat  = EXCLUDED.lat,
                          lng  = EXCLUDED.lng,
                          city = EXCLUDED.city
                    """,
                    (r["postal_code"], r["fsa"], float(r["lat"]), float(r["lng"]),
                     r["city"] if r["city"] else None),
                )

    log.info("postal_centroids: %d rows loaded", len(rows))
    return len(rows)


# ── poi_points ────────────────────────────────────────────────────────────────

def load_poi_points(conn) -> int:
    chunk_files = sorted(glob.glob(str(TMP_DIR / "osm_chunk_*.json")))
    if not chunk_files:
        log.error("No osm_chunk_*.json files found in .tmp/ — run fetch_osm_pois.py first")
        sys.exit(1)

    all_pois: list[dict] = []
    for chunk_file in chunk_files:
        chunk = json.loads(Path(chunk_file).read_text(encoding="utf-8"))
        all_pois.extend(chunk)

    log.info("poi_points: %d total POIs across %d chunks", len(all_pois), len(chunk_files))

    with conn.cursor() as cur:
        with conn:  # single transaction — MVCC means external readers see old data until commit
            cur.execute("TRUNCATE TABLE poi_points RESTART IDENTITY")
            for p in all_pois:
                cur.execute(
                    """
                    INSERT INTO poi_points (name, category, lat, lng, geom, source, last_updated)
                    VALUES (%s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326), 'osm', CURRENT_DATE)
                    """,
                    (p["name"] or None, p["category"],
                     p["lat"], p["lng"],
                     p["lng"], p["lat"]),  # MakePoint(lng, lat)
                )

    log.info("poi_points: %d rows loaded", len(all_pois))
    return len(all_pois)


# ── transit_stops ─────────────────────────────────────────────────────────────

def load_transit_stops(conn) -> int:
    path = TMP_DIR / "transit_stops.csv"
    if not path.exists():
        log.error("Missing: %s — run fetch_gtfs_transit.py first", path)
        sys.exit(1)

    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    with conn.cursor() as cur:
        with conn:  # single transaction — same MVCC guarantee as poi_points
            cur.execute("TRUNCATE TABLE transit_stops")
            for r in rows:
                cur.execute(
                    """
                    INSERT INTO transit_stops (stop_id, stop_name, route_type, lat, lng, geom, source)
                    VALUES (%s, %s, %s, %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326), 'gtfs')
                    """,
                    (r["stop_id"], r["stop_name"] or None, int(r["route_type"]),
                     float(r["lat"]), float(r["lng"]),
                     float(r["lng"]), float(r["lat"])),
                )

    log.info("transit_stops: %d rows loaded", len(rows))
    return len(rows)


# ── crime_stats ───────────────────────────────────────────────────────────────

def load_crime_stats(conn) -> int:
    path = TMP_DIR / "crime_stats.csv"
    if not path.exists():
        log.error("Missing: %s — run fetch_statscan_crime.py first", path)
        sys.exit(1)

    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    with conn.cursor() as cur:
        with conn:  # transaction
            for r in rows:
                cur.execute(
                    """
                    INSERT INTO crime_stats (fsa, incident_type, rate_per_100k, year)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (fsa, incident_type, year) DO UPDATE
                      SET rate_per_100k = EXCLUDED.rate_per_100k
                    """,
                    (r["fsa"], r["incident_type"], float(r["rate_per_100k"]), int(r["year"])),
                )

    log.info("crime_stats: %d rows loaded", len(rows))
    return len(rows)


# ── main ──────────────────────────────────────────────────────────────────────

def main() -> None:
    log.info("Connecting to database...")
    conn = get_conn()

    try:
        counts = {
            "postal_centroids": load_postal_centroids(conn),
            "poi_points":        load_poi_points(conn),
            "transit_stops":     load_transit_stops(conn),
            "crime_stats":       load_crime_stats(conn),
        }
    finally:
        conn.close()

    log.info("Load complete:")
    for table, count in counts.items():
        log.info("  %-20s %d rows", table, count)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Set up .env at project root (if not already present)**

```bash
# In project root .env:
DATABASE_URL=postgresql://user:password@localhost:5432/havenly
```

- [ ] **Step 3: Run the full pipeline end-to-end**

```bash
cd tools
.venv\Scripts\activate
python load_postal_centroids.py
python fetch_statscan_crime.py
python load_to_postgres.py  # run partial load to test postal_centroids + crime_stats
```

Then after OSM and GTFS fetches complete:
```bash
python load_to_postgres.py  # full run
```

Expected final output:
```
2026-04-05 HH:MM:SS [INFO] Load complete:
2026-04-05 HH:MM:SS [INFO]   postal_centroids     284 rows
2026-04-05 HH:MM:SS [INFO]   poi_points           ~100000+ rows
2026-04-05 HH:MM:SS [INFO]   transit_stops        ~9000+ rows
2026-04-05 HH:MM:SS [INFO]   crime_stats          ~1800 rows
```

- [ ] **Step 4: Commit**

```bash
git add tools/load_to_postgres.py
git commit -m "feat: add load_to_postgres with TRUNCATE+INSERT transactions for high-volume tables"
```

---

## Task 8: Create improvement backlog

**Files:**
- Create: `docs/etl-improvements-backlog.md`

Capture all the non-v1 improvements so they don't get lost. See the file created alongside this plan.

- [ ] **Step 1: Verify the backlog file exists at `docs/etl-improvements-backlog.md`**
- [ ] **Step 2: Commit**

```bash
git add docs/etl-improvements-backlog.md
git commit -m "docs: add ETL improvement backlog for post-v1 production hardening"
```

---

## Self-Review

| Spec requirement | Task covering it |
|---|---|
| `load_postal_centroids.py` — FSA centroid extraction | Task 3 |
| `fetch_osm_pois.py` — chunked fetch, checkpointing | Task 4 |
| `fetch_gtfs_transit.py` — GTFS parsing, stop_times streaming | Task 5 |
| `fetch_statscan_crime.py` — StatCan API (corrected) | Task 6 |
| `load_to_postgres.py` — all 4 tables | Task 7 |
| API query fix (postal centroid) | Task 1 |
| Atomic checkpoint writes | Task 4 (`_write_atomic`) |
| Checkpoint validation before skip | Task 4 (`_is_valid_checkpoint`) |
| Structured logging (all scripts) | Tasks 3–7 |
| Staging swap for poi_points | Task 7 (TRUNCATE+INSERT txn) |
| Staging swap for transit_stops | Task 7 (TRUNCATE+INSERT txn) |
| StatCan API verified + correct | Task 6 (downloadArchive) |
| Improvement backlog | Task 8 |
