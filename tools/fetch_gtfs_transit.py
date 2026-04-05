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
