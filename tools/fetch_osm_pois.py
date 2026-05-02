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
HEADERS = {"User-Agent": "RealEstateNeighbourhoodScan/1.0 (neighbourhood scoring research)"}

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

# Overpass QL: fetch nodes, ways, and relations matching target tags.
# `out center` emits a center{lat,lon} sub-object for ways/relations.
# bbox order: south, west, north, east
QUERY_TEMPLATE = """
[out:json][timeout:180];
(
  nwr["amenity"~"^(restaurant|cafe|fast_food|bar|nightclub|cinema|theatre|hospital|clinic|doctors|dentist|pharmacy|school|childcare|kindergarten|fitness_centre|community_centre|library|sports_centre)$"]({s},{w},{n},{e});
  nwr["shop"~"^(supermarket|convenience)$"]({s},{w},{n},{e});
  nwr["leisure"~"^(park|nature_reserve|dog_park|fitness_centre|sports_centre)$"]({s},{w},{n},{e});
);
out center;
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
            resp = requests.post(OVERPASS_URL, data={"data": query}, headers=HEADERS, timeout=200)
            resp.raise_for_status()
            elements = resp.json().get("elements", [])

            pois = []
            for el in elements:
                tags = el.get("tags", {})
                category = _resolve_category(tags)
                if category is None:
                    continue
                center = el.get("center") or {}
                lat = el.get("lat") or center.get("lat")
                lng = el.get("lon") or center.get("lon")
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
