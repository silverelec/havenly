# OSM `nwr` Fix + Postal Precision Improvements

**Date:** 2026-05-01
**Status:** Approved

## Problem

Two data quality issues degrade scoring accuracy:

1. **OSM parks and schools are missing.** `fetch_osm_pois.py` queries only `node` elements. In OSM, parks are almost always polygon ways or relations (a park boundary), and schools are usually ways. Node-only queries silently miss these features.

2. **All postal codes in the same FSA score identically.** `postal_geocache` permanently caches StatCan FSA centroids (source `fsa_fallback`) written on the first request for each postal code when Nominatim returns no result. Every subsequent V5C* code resolves to the same cached FSA centroid, so POI queries are centered on the same point regardless of where within the FSA the user actually lives.

---

## Fix 1 — OSM `nwr` query ([fetch_osm_pois.py](../../tools/fetch_osm_pois.py))

### Query change

Replace all three `node[...]` lines in `QUERY_TEMPLATE` with `nwr[...]` (node/way/relation) and change `out body;` to `out center;`.

`out center` instructs Overpass to emit a `center` object for ways and relations containing their computed centroid lat/lng. Nodes continue to carry top-level `lat`/`lon` as before.

**Before:**
```
node["amenity"~"..."]({s},{w},{n},{e});
node["shop"~"..."]({s},{w},{n},{e});
node["leisure"~"..."]({s},{w},{n},{e});
...
out body;
```

**After:**
```
nwr["amenity"~"..."]({s},{w},{n},{e});
nwr["shop"~"..."]({s},{w},{n},{e});
nwr["leisure"~"..."]({s},{w},{n},{e});
...
out center;
```

### Parser change

In `_fetch_chunk`, the lat/lng extraction must handle both element types:

```python
center = el.get("center") or {}
lat = el.get("lat") or center.get("lat")
lng = el.get("lon") or center.get("lon")
```

For nodes: `lat`/`lon` are top-level (unchanged).
For ways/relations: coordinates live inside `el["center"]["lat"]` / `el["center"]["lon"]`.

### Operational step

Delete all existing `.tmp/osm_chunk_*.json` files before the next run so chunks are re-fetched with the corrected query. The existing checkpoint/resumability logic handles partial re-runs.

---

## Fix 2 — Postal geocoding chain ([geocoding.py](../../api/geocoding.py))

### Root cause

`resolve_postal` calls `_write_geocache(..., "fsa_fallback")` when Nominatim returns no 6-digit result, permanently caching the StatCan polygon centroid per postal code. `ON CONFLICT DO NOTHING` means this stale entry is never overwritten. All `V5C*` codes that hit the FSA fallback path end up with identical coordinates.

### New 4-step resolution chain

| Step | Source | Cache write? | Source label |
|------|--------|-------------|--------------|
| 1 | `postal_geocache` DB lookup | — | — |
| 2 | Nominatim `postalcode=V5C1A1` (6-digit exact) | Yes | `nominatim` |
| 3 | Nominatim `postalcode=V5C` (FSA-level) | Yes | `nominatim_fsa` |
| 4 | StatCan FSA centroid from `postal_centroids` | **No** | — |

**Step 3** is new. When the 6-digit Nominatim call returns nothing, a second call with just the FSA (3 digits) reliably returns a building-weighted OSM centroid — meaningfully more accurate than the StatCan polygon centroid for dense urban areas. The result is cached per 6-digit code so Nominatim is called at most twice per code lifetime.

**Step 4** is the final safety net, now deliberately uncached. Returning the StatCan centroid without caching it means the next request for that code will retry Nominatim, picking up future coverage improvements.

### Precision expectations

- Where Nominatim has 6-digit LDU data (common in dense Vancouver/Burnaby): street-level precision.
- Where Nominatim has only FSA data: neighbourhood-level (building-weighted centroid, materially better than StatCan polygon centroid).
- Rural/sparse areas: StatCan FSA centroid as last resort, retried on every request.

### Data cleanup

Purge all stale `fsa_fallback` entries so previously-cached codes go through the new chain:

```sql
DELETE FROM postal_geocache WHERE source = 'fsa_fallback';
```

### Schema

No DDL changes. `source VARCHAR(20)` in `postal_geocache` already accommodates `nominatim_fsa` (13 chars).

### Test impact

`tests/test_geocoding.py` — `test_resolve_postal_falls_back_to_fsa_on_nominatim_failure` must be updated to:
1. Mock two Nominatim calls failing (6-digit + FSA).
2. Assert `conn.execute` (geocache write) is **not** called (StatCan fallback is no longer cached).

---

## Files Changed

| File | Change |
|------|--------|
| `tools/fetch_osm_pois.py` | `node` → `nwr`, `out body` → `out center`, lat/lng parser |
| `api/geocoding.py` | 4-step chain, remove FSA fallback cache write |
| `tests/test_geocoding.py` | Update FSA fallback test (2 Nominatim calls, no cache write) |
| DB (migration) | `DELETE FROM postal_geocache WHERE source = 'fsa_fallback'` |
| `.tmp/osm_chunk_*.json` | Delete to force re-fetch |
