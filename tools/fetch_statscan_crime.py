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
# Static CSV export — the old downloadArchive endpoint was retired.
# n1/tbl/csv/ mirrors are stable and do not require auth.
DOWNLOAD_URL = "https://www150.statcan.gc.ca/n1/tbl/csv/35100177-eng.zip"
CSV_NAME_IN_ZIP = "35100177.csv"  # filename inside the zip (no -eng suffix)

# Hardcoded FSA prefix (first 2 chars) → CMA name prefix as it appears in the StatCan CSV.
# StatCan GEO values include a DGUID code: "Vancouver, British Columbia [59933]".
# We match by startswith() so DGUID changes don't break the lookup.
# FSA prefixes NOT listed here will get no crime data (city=None FSAs).
# See docs/etl-improvements-backlog.md for the spatial-join improvement.
FSA_PREFIX_TO_CMA: dict[str, str] = {
    # Vancouver CMA (listed as "Vancouver, British Columbia [59933]" in table 35-10-0177-01)
    "V3": "Vancouver, British Columbia",
    "V4": "Vancouver, British Columbia",
    "V5": "Vancouver, British Columbia",
    "V6": "Vancouver, British Columbia",
    "V7": "Vancouver, British Columbia",
    # Victoria CMA
    "V8": "Victoria, British Columbia",
    "V9": "Victoria, British Columbia",
    # Kelowna CMA
    "V1": "Kelowna, British Columbia",
    # Abbotsford-Mission CMA (V2 also partially covers Kelowna — use Abbotsford as primary)
    "V2": "Abbotsford-Mission, British Columbia",
}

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

    # Filter: BC geographies, rate statistic, non-empty value.
    # StatCan GEO values include a DGUID suffix (e.g. "Vancouver, British Columbia [59933]")
    # so we match by startswith() against the prefix strings in FSA_PREFIX_TO_CMA.
    bc_cma_prefixes = set(FSA_PREFIX_TO_CMA.values())
    def _geo_matches(geo: str) -> bool:
        return any(geo.startswith(prefix) for prefix in bc_cma_prefixes)

    filtered = [
        r for r in rows
        if _geo_matches(r.get("GEO", ""))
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

    # Build CMA prefix → {incident_type → rate} lookup.
    # GEO values include a DGUID suffix; strip it by matching against known prefixes
    # so the key aligns with FSA_PREFIX_TO_CMA values for the FSA expansion below.
    def _geo_to_prefix(geo: str) -> str | None:
        for prefix in bc_cma_prefixes:
            if geo.startswith(prefix):
                return prefix
        return None

    cma_data: dict[str, dict[str, float]] = {}
    for r in latest_rows:
        cma_prefix = _geo_to_prefix(r["GEO"])
        if cma_prefix is None:
            continue
        incident_type = _to_snake(r.get("Violations", r.get("violations", "")))
        try:
            rate = float(r["VALUE"])
        except ValueError:
            continue
        if cma_prefix not in cma_data:
            cma_data[cma_prefix] = {}
        cma_data[cma_prefix][incident_type] = rate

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
