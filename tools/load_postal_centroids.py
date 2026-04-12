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
    # geopandas 1.x uses pyogrio (GDAL) by default. GDAL's /vsizip/ requires:
    # 1. Forward slashes on Windows (use as_posix())
    # 2. An explicit path to the .shp inside the zip (GDAL won't auto-discover
    #    shapefiles nested in a subdirectory within the archive)
    import zipfile as _zf
    with _zf.ZipFile(ZIP_PATH) as _z:
        shp_inner = next(n for n in _z.namelist() if n.endswith(".shp"))
    gdal_path = f"/vsizip/{ZIP_PATH.as_posix()}/{shp_inner}"
    gdf = gpd.read_file(gdal_path)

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
