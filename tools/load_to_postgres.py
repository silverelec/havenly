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
