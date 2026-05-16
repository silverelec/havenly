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
            # CSV CITY col is uppercase and inconsistently named; FSA_TO_CITY is the canonical mapping.
            city = FSA_TO_CITY.get(fsa)
            rows_out.append({
                "postal_code": postal_code,
                "fsa": fsa,
                "lat": lat,
                "lng": lng,
                "city": city or "",
            })

    log.info("BC postal codes loaded: %d (skipped %d)", len(rows_out), skipped)

    from collections import Counter
    code_counts = Counter(r["postal_code"] for r in rows_out)
    dupes = [c for c, n in code_counts.items() if n > 1]
    if dupes:
        log.warning("%d duplicate postal codes in source CSV (last-write-wins in DB): %s",
                    len(dupes), dupes[:10])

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
