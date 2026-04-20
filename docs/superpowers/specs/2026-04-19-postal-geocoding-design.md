# Postal Code Geocoding — Design Spec

**Date:** 2026-04-19  
**Status:** Approved  
**Branch:** feat/etl-pipeline

---

## Problem

The system currently resolves any 6-character postal code to its FSA (3-char) centroid from the `postal_centroids` table. Two postal codes in the same FSA (e.g. V5C 0L5 and V5C 9Z9) return identical coordinates and identical scores, even though they may be in meaningfully different parts of the neighbourhood. The goal is to resolve to true 6-character precision using Nominatim geocoding, with a DB-persisted cache so Nominatim is called at most once per unique postal code in the app's lifetime.

---

## Constraints

- **Traffic:** Medium — hundreds of unique postal code lookups per day. Public Nominatim's 1 req/s limit is acceptable.
- **Fallback:** Silent — if Nominatim is unreachable or returns no result, fall back to the FSA centroid without surfacing an error to the user.
- **Validation:** Only BC postal codes (prefix `V`) are accepted. Non-V codes return HTTP 400 immediately.
- **Production:** Changes must be safe to deploy without downtime. No destructive migrations.

---

## Architecture

Three changes, isolated from each other:

1. **New DB table `postal_geocache`** — permanent store of resolved postal codes.
2. **New module `api/geocoding.py`** — owns the full resolution chain.
3. **Two small edits to `api/routers/scan.py`** — validation + wiring.

`postal_centroids`, `fsa_scores`, and all ETL scripts are untouched.

---

## DB Schema

```sql
CREATE TABLE postal_geocache (
    postal_code  VARCHAR(6)        PRIMARY KEY,
    lat          DOUBLE PRECISION  NOT NULL,
    lng          DOUBLE PRECISION  NOT NULL,
    fsa          CHAR(3)           NOT NULL,
    source       VARCHAR(20)       NOT NULL,  -- 'nominatim' | 'fsa_fallback'
    created_at   TIMESTAMPTZ       DEFAULT NOW()
);
```

- No TTL/expiry: postal code coordinates are stable.
- `source` column enables monitoring of Nominatim success rate vs fallback rate.

---

## `api/geocoding.py` — Resolution Chain

Public interface: `async def resolve_postal(conn, postal_clean) -> dict`

Returns `{lat, lng, city}`. Raises `HTTPException(404)` only if both Nominatim and FSA fallback fail (genuine unknown code).

**Chain:**

1. Query `postal_geocache WHERE postal_code = $1` → return immediately if found.
2. Call Nominatim:
   - URL: `https://nominatim.openstreetmap.org/search`
   - Params: `postalcode=<code>&country=CA&format=json&limit=1`
   - Headers: `User-Agent: RealEstateNeighbourhoodScan/1.0`
   - Timeout: 3 seconds
3. If Nominatim succeeds → insert into `postal_geocache` with `source='nominatim'`, return.
4. If Nominatim fails (timeout, HTTP error, empty result) → fetch FSA centroid from `postal_centroids`, insert into `postal_geocache` with `source='fsa_fallback'`, return.
5. If FSA centroid missing → raise `HTTPException(404, "Postal code not found.")`.

**DB write on Nominatim result:** Fire-and-forget — a write failure does not break the response. The next request for that code will call Nominatim again.

---

## `api/routers/scan.py` Changes

1. **V-prefix validation** — after cleaning the postal string, before any DB or network calls:
   ```python
   if not postal_clean.startswith("V"):
       raise HTTPException(400, "Only BC postal codes (starting with V) are supported.")
   ```

2. **Replace centroid lookup:**
   ```python
   # Before
   centroid = await get_postal_centroid(conn, postal_clean)
   if not centroid:
       raise HTTPException(404, ...)
   
   # After
   centroid = await resolve_postal(conn, postal_clean)
   ```

3. **Cache key precision** — change from FSA-level to postal-level so that two codes in the same FSA with different centroids don't share a cached score:
   ```python
   # Before
   cache_key = f"{fsa}:{persona}"
   
   # After
   cache_key = f"{postal_clean}:{persona}"
   ```

---

## Data Flow (happy path)

```
GET /api/scan?postal=V5C+0L5&persona=solo
  → clean → "V5C0L5"
  → validate V prefix → pass
  → check in-memory cache "V5C0L5:solo" → miss
  → open DB connection
      → resolve_postal("V5C0L5")
          → check postal_geocache → miss
          → call Nominatim → {lat: 49.248, lng: -122.997}
          → insert postal_geocache (source='nominatim')
          → return {lat, lng, city}
  → score using precise lat/lng
  → store in in-memory cache "V5C0L5:solo"
  → return ScanResponse
```

---

## Files Changed

| File | Change |
|------|--------|
| `schema.sql` | Add `postal_geocache` table |
| `api/geocoding.py` | New module — resolution chain |
| `api/routers/scan.py` | V-prefix validation, swap centroid call, update cache key |

---

## Out of Scope

- Bulk pre-geocoding of all BC postal codes (can be added later as an ETL step)
- Nominatim self-hosting (public endpoint is sufficient for medium traffic)
- Cache eviction / TTL (coordinates don't change)
- Non-BC postal code support
