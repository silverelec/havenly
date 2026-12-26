# OSM nwr Fix + Postal Precision Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix two data-quality bugs: OSM queries missing polygon parks/schools (node-only), and postal codes in the same FSA resolving to an identical centroid.

**Architecture:** Two independent changes — (1) swap `node` → `nwr` in the Overpass query and update the lat/lng extractor to read `center` sub-objects for ways/relations; (2) insert a new FSA-level Nominatim step between the 6-digit Nominatim call and the StatCan fallback, and remove the cache-write from the StatCan path so stale FSA centroids can't be permanently frozen.

**Tech Stack:** Python 3.11, requests (Overpass), httpx (Nominatim), asyncpg (PostgreSQL), pytest, unittest.mock

---

## File Map

| File | Action |
|------|--------|
| `tests/test_fetch_osm_pois.py` | **Create** — unit tests for center-coordinate parsing |
| `tools/fetch_osm_pois.py` | **Modify** — `node` → `nwr`, `out body` → `out center`, lat/lng extractor |
| `tests/test_geocoding.py` | **Modify** — update FSA fallback test; add nominatim_fsa test |
| `api/geocoding.py` | **Modify** — 4-step chain; generalize `_call_nominatim`; remove FSA cache write |
| DB (manual step) | **SQL** — `DELETE FROM postal_geocache WHERE source = 'fsa_fallback'` |
| `.tmp/osm_chunk_*.json` | **Delete** — force re-fetch with corrected query |

---

## Task 1: Write failing tests for OSM center-coordinate parsing

**Files:**
- Create: `tests/test_fetch_osm_pois.py`

- [ ] **Step 1: Create the test file**

```python
"""Tests for tools/fetch_osm_pois.py — coordinate extraction for nodes and ways."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from unittest.mock import MagicMock, patch


def _make_mock_response(elements):
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"elements": elements}
    return mock_resp


def test_fetch_chunk_extracts_node_coordinates():
    """Node elements with top-level lat/lon are extracted correctly."""
    from fetch_osm_pois import _fetch_chunk

    elements = [
        {"type": "node", "lat": 49.248, "lon": -122.997, "tags": {"amenity": "school"}},
    ]
    with patch("fetch_osm_pois.requests.post", return_value=_make_mock_response(elements)):
        result = _fetch_chunk(1, {"name": "Test", "bbox": (49.0, -123.5, 49.5, -122.5)})

    assert len(result) == 1
    assert result[0]["lat"] == 49.248
    assert result[0]["lng"] == -122.997
    assert result[0]["category"] == "schools"


def test_fetch_chunk_extracts_way_center_coordinates():
    """Way/relation elements with center sub-object are extracted correctly."""
    from fetch_osm_pois import _fetch_chunk

    elements = [
        {
            "type": "way",
            "center": {"lat": 49.260, "lon": -123.010},
            "tags": {"leisure": "park"},
        },
    ]
    with patch("fetch_osm_pois.requests.post", return_value=_make_mock_response(elements)):
        result = _fetch_chunk(1, {"name": "Test", "bbox": (49.0, -123.5, 49.5, -122.5)})

    assert len(result) == 1
    assert result[0]["lat"] == 49.260
    assert result[0]["lng"] == -123.010
    assert result[0]["category"] == "parks"


def test_fetch_chunk_skips_elements_without_coordinates():
    """Elements lacking both top-level and center coordinates are silently dropped."""
    from fetch_osm_pois import _fetch_chunk

    elements = [
        {"type": "way", "tags": {"amenity": "school"}},
    ]
    with patch("fetch_osm_pois.requests.post", return_value=_make_mock_response(elements)):
        result = _fetch_chunk(1, {"name": "Test", "bbox": (49.0, -123.5, 49.5, -122.5)})

    assert result == []
```

- [ ] **Step 2: Run tests to verify the way-center test fails**

```
cd "c:\Users\Rahul\Documents\Agentic Workflows\Real Estate Neighbourhood Scan"
python -m pytest tests/test_fetch_osm_pois.py -v
```

Expected output:
```
PASSED  test_fetch_chunk_extracts_node_coordinates
FAILED  test_fetch_chunk_extracts_way_center_coordinates
PASSED  test_fetch_chunk_skips_elements_without_coordinates
```

The way-center test fails because `_fetch_chunk` currently reads only `el.get("lat")` / `el.get("lon")` — way elements have no top-level lat/lon and are silently dropped.

---

## Task 2: Implement the OSM nwr fix and verify tests pass

**Files:**
- Modify: `tools/fetch_osm_pois.py`

- [ ] **Step 1: Replace the QUERY_TEMPLATE**

In `tools/fetch_osm_pois.py`, replace lines 74–82 (the `QUERY_TEMPLATE` constant):

```python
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
```

- [ ] **Step 2: Update the lat/lng extractor in `_fetch_chunk`**

Inside `_fetch_chunk`, replace the current lat/lng lines (the block that reads `lat = el.get("lat")` and `lng = el.get("lon")`) with:

```python
center = el.get("center") or {}
lat = el.get("lat") or center.get("lat")
lng = el.get("lon") or center.get("lon")
```

The full updated `pois` loop inside `_fetch_chunk` should read:

```python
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
```

- [ ] **Step 3: Run tests to verify all three pass**

```
python -m pytest tests/test_fetch_osm_pois.py -v
```

Expected:
```
PASSED  test_fetch_chunk_extracts_node_coordinates
PASSED  test_fetch_chunk_extracts_way_center_coordinates
PASSED  test_fetch_chunk_skips_elements_without_coordinates
3 passed
```

- [ ] **Step 4: Run full test suite to verify no regressions**

```
python -m pytest tests/ -v
```

Expected: all pre-existing tests continue to pass.

- [ ] **Step 5: Commit**

```bash
git add tests/test_fetch_osm_pois.py tools/fetch_osm_pois.py
git commit -m "fix: OSM nwr query — include ways/relations, parse center coordinates"
```

---

## Task 3: Write failing tests for the 4-step geocoding chain

**Files:**
- Modify: `tests/test_geocoding.py`

- [ ] **Step 1: Update `test_resolve_postal_falls_back_to_fsa_on_nominatim_failure`**

Replace the entire function (lines 66–89) with the version below. Key changes: docstring updated to mention two Nominatim calls; assert `conn.execute.assert_not_called()` instead of asserting the `fsa_fallback` source.

```python
def test_resolve_postal_falls_back_to_fsa_on_nominatim_failure():
    """Cache miss + 6-digit Nominatim error + FSA Nominatim error → StatCan centroid, NOT cached."""
    from geocoding import resolve_postal

    conn = AsyncMock()
    # Call 1: geocache miss. Call 2: FSA row from postal_centroids.
    conn.fetchrow = AsyncMock(side_effect=[
        None,
        {"lat": 49.24, "lng": -122.99, "city": "Burnaby"},
    ])
    conn.execute = AsyncMock()

    with patch("geocoding.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        # Both the 6-digit and FSA-level Nominatim calls raise an exception
        mock_client.get = AsyncMock(side_effect=Exception("connection timeout"))
        mock_client_cls.return_value = mock_client

        result = run(resolve_postal(conn, "V5C0L5"))

    assert result == {"lat": 49.24, "lng": -122.99, "city": "Burnaby"}
    # StatCan fallback must NOT be written to geocache
    conn.execute.assert_not_called()
```

- [ ] **Step 2: Add `test_resolve_postal_uses_nominatim_fsa_on_6digit_failure`**

Insert this new test after `test_resolve_postal_falls_back_to_fsa_on_nominatim_failure` (before the 404 test):

```python
def test_resolve_postal_uses_nominatim_fsa_on_6digit_failure():
    """Cache miss + 6-digit Nominatim returns empty + FSA Nominatim succeeds → cached as 'nominatim_fsa'."""
    from geocoding import resolve_postal

    conn = AsyncMock()
    # Call 1: geocache miss. Call 2: city lookup from postal_centroids.
    conn.fetchrow = AsyncMock(side_effect=[
        None,
        {"city": "Burnaby"},
    ])
    conn.execute = AsyncMock()

    mock_empty_resp = MagicMock()
    mock_empty_resp.raise_for_status = MagicMock()
    mock_empty_resp.json.return_value = []  # 6-digit returns no results

    mock_fsa_resp = MagicMock()
    mock_fsa_resp.raise_for_status = MagicMock()
    mock_fsa_resp.json.return_value = [{"lat": "49.2500", "lon": "-122.9900"}]

    with patch("geocoding.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        # First call (6-digit) → empty; second call (FSA) → result
        mock_client.get = AsyncMock(side_effect=[mock_empty_resp, mock_fsa_resp])
        mock_client_cls.return_value = mock_client

        result = run(resolve_postal(conn, "V5C0L5"))

    assert result["lat"] == pytest.approx(49.2500)
    assert result["lng"] == pytest.approx(-122.9900)
    assert result["city"] == "Burnaby"
    conn.execute.assert_called_once()
    assert conn.execute.call_args[0][5] == "nominatim_fsa"
```

- [ ] **Step 3: Run geocoding tests to verify the two modified/new tests fail**

```
python -m pytest tests/test_geocoding.py -v
```

Expected:
```
PASSED  test_resolve_postal_returns_geocache_hit
PASSED  test_resolve_postal_calls_nominatim_on_cache_miss
FAILED  test_resolve_postal_falls_back_to_fsa_on_nominatim_failure
FAILED  test_resolve_postal_uses_nominatim_fsa_on_6digit_failure
PASSED  test_resolve_postal_raises_404_when_all_sources_fail
```

`test_resolve_postal_raises_404_when_all_sources_fail` already passes because it patches `.get` to always raise, which covers both Nominatim calls in the new chain.

---

## Task 4: Implement the 4-step geocoding chain

**Files:**
- Modify: `api/geocoding.py`

- [ ] **Step 1: Generalize `_call_nominatim` to accept any postal string**

Rename the parameter `postal_clean` → `postal` in `_call_nominatim` and update the log line. The full updated function:

```python
async def _call_nominatim(postal: str) -> tuple[float | None, float | None]:
    """Call Nominatim with any postal string (6-digit or FSA). Returns (lat, lng) or (None, None)."""
    try:
        async with httpx.AsyncClient(headers=NOMINATIM_HEADERS, timeout=NOMINATIM_TIMEOUT) as client:
            resp = await client.get(NOMINATIM_URL, params={
                "postalcode": postal,
                "country": "CA",
                "format": "json",
                "limit": 1,
            })
            resp.raise_for_status()
            results = resp.json()
            if results:
                return float(results[0]["lat"]), float(results[0]["lon"])
    except Exception as exc:
        log.warning("Nominatim lookup failed for %s: %s", postal, exc)
    return None, None
```

- [ ] **Step 2: Update `resolve_postal` to the 4-step chain**

Replace the entire `resolve_postal` function with:

```python
async def resolve_postal(conn: asyncpg.Connection, postal_clean: str) -> dict:
    """
    Resolve a cleaned 6-char postal code to {lat, lng, city}.
    Raises HTTPException(404) only if DB geocache, Nominatim (6-digit), Nominatim (FSA),
    and StatCan FSA centroid all fail.
    """
    fsa = postal_clean[:3]

    # 1. DB geocache hit
    cached = await conn.fetchrow(
        "SELECT lat, lng FROM postal_geocache WHERE postal_code = $1",
        postal_clean,
    )
    if cached:
        city = await _get_city(conn, fsa)
        return {"lat": cached["lat"], "lng": cached["lng"], "city": city}

    # 2. Nominatim 6-digit exact
    nom_lat, nom_lng = await _call_nominatim(postal_clean)
    if nom_lat is not None:
        await _write_geocache(conn, postal_clean, nom_lat, nom_lng, fsa, "nominatim")
        city = await _get_city(conn, fsa)
        return {"lat": nom_lat, "lng": nom_lng, "city": city}

    # 3. Nominatim FSA-level (building-weighted centroid, cached per 6-digit code)
    fsa_nom_lat, fsa_nom_lng = await _call_nominatim(fsa)
    if fsa_nom_lat is not None:
        await _write_geocache(conn, postal_clean, fsa_nom_lat, fsa_nom_lng, fsa, "nominatim_fsa")
        city = await _get_city(conn, fsa)
        return {"lat": fsa_nom_lat, "lng": fsa_nom_lng, "city": city}

    # 4. StatCan FSA centroid — last resort, deliberately not cached so future
    #    Nominatim coverage improvements are picked up on the next request
    fsa_row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE fsa = $1 LIMIT 1",
        fsa,
    )
    if not fsa_row:
        raise HTTPException(404, f"Postal code {postal_clean!r} not found.")

    return {"lat": fsa_row["lat"], "lng": fsa_row["lng"], "city": fsa_row["city"] or ""}
```

Also update the module docstring at the top of `api/geocoding.py` to reflect the new 4-step chain:

```python
"""
Postal code resolution chain for /api/scan.

resolve_postal(conn, postal_clean) -> {"lat": float, "lng": float, "city": str}

Chain:
  1. postal_geocache table (DB hit → return immediately)
  2. Nominatim 6-digit exact (cached as 'nominatim' on hit)
  3. Nominatim FSA-level (cached as 'nominatim_fsa' on hit)
  4. StatCan FSA centroid — not cached, retried every request
  5. HTTPException(404) if all four fail
"""
```

- [ ] **Step 3: Run geocoding tests to verify all pass**

```
python -m pytest tests/test_geocoding.py -v
```

Expected:
```
PASSED  test_resolve_postal_returns_geocache_hit
PASSED  test_resolve_postal_calls_nominatim_on_cache_miss
PASSED  test_resolve_postal_falls_back_to_fsa_on_nominatim_failure
PASSED  test_resolve_postal_uses_nominatim_fsa_on_6digit_failure
PASSED  test_resolve_postal_raises_404_when_all_sources_fail
5 passed
```

- [ ] **Step 4: Run full test suite**

```
python -m pytest tests/ -v
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add api/geocoding.py tests/test_geocoding.py
git commit -m "fix: 4-step postal resolution — add nominatim_fsa step, drop fsa_fallback cache"
```

---

## Task 5: Data cleanup

**Files:**
- `.tmp/osm_chunk_*.json` — delete
- DB — purge stale fsa_fallback rows

- [ ] **Step 1: Delete stale OSM chunk files**

```bash
rm -f ".tmp/osm_chunk_"*.json
```

Verify they are gone:
```bash
ls .tmp/osm_chunk_*.json 2>/dev/null || echo "All chunk files deleted"
```

- [ ] **Step 2: Purge stale geocache entries**

Connect to the PostgreSQL database and run:

```sql
DELETE FROM postal_geocache WHERE source = 'fsa_fallback';
```

Then verify:
```sql
SELECT COUNT(*) FROM postal_geocache WHERE source = 'fsa_fallback';
-- Expected: 0
```

- [ ] **Step 3: Commit the cleanup note**

```bash
git add -A
git commit -m "chore: clear stale OSM chunks and fsa_fallback geocache entries"
```

(Only commit if there are any tracked file changes. The SQL step is out-of-band; no migration file is required per the spec.)
