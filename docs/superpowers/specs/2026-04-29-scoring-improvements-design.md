# Scoring System Improvements — Design Spec

**Date:** 2026-04-29  
**Status:** Approved  
**Scope:** Fixes 1, 2, 3, 4, 5, 6 (Fix 7 dropped — `overall_score` kept as-is)

---

## Context

The current scorer uses a hard-capped linear formula (`count / expected`, capped at 1.0 × 100).
This produces score distributions that cluster at 100 for dense urban areas and fail to differentiate
neighbourhoods meaningfully. Six targeted fixes address accuracy, distribution, and crime nuance.

---

## Fix 1 — Logarithmic ceiling

**Where:** `api/scoring/engine.py:raw_score()`, `tools/score_fsa.py:compute_category_scores()`

Replace the linear hard-cap:
```python
round(min(count / EXPECTED[cat], 1.0) * 100)
```
With a log curve:
```python
min(round(70 * math.log(count + 1) / math.log(expected + 1)), 100)
```
Properties: expected count → ~70, 2× expected → ~85, 4× expected → ~92. Never hard-caps.
`invert_crime_score()` is unchanged.

**Rename:** `raw_score(poi_count, expected_count)` → `log_score(count, expected)` to reflect new semantics.
Update all call sites in `scan.py` and `score_fsa.py`.

---

## Fix 5 — Percentile normalisation (post-process in ETL only)

**Where:** `tools/score_fsa.py:main()`

After all FSAs are scored, normalise each of the 10 category scores to a city-level percentile:
```python
percentile = count(FSAs in same city with lower raw score) / count(all FSAs in city)
normalised = round(percentile * 100)
```
Applied to all 10 category scores before writing to `fsa_scores`.  
**Scope:** ETL batch scorer only. The live `/api/scan` endpoint continues to return raw log-scaled scores (no percentile lookup at request time).

---

## Fix 2 — Distance-weighted POI count

**Where:** `api/db/queries.py:count_pois_in_radius()`, `tools/score_fsa.py` inline SQL

Replace `COUNT(*)` with a linear-decay weighted sum:
```sql
SELECT COALESCE(SUM(1.0 - ST_Distance(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography) / $4), 0)
FROM poi_points
WHERE category = $3
AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)
```
Returns `float` (was `int`). Feed directly into `log_score()` as `count`.
Apply the same change to `count_transit_stops()` (without the route-type weighting; Fix 3 handles that separately).

---

## Fix 3 — Transit quality tiers

**Where:** `api/db/queries.py:count_transit_stops()`, `api/scoring/weights.py`

Rewrite `count_transit_stops` to weight by GTFS `route_type`:
- route_type IN (0, 1, 2) → weight 3.0 (subway / rail / tram)
- route_type = 3 → weight 1.0 (bus)
- else → weight 0.5

```sql
SELECT COALESCE(SUM(
  CASE WHEN route_type IN (0,1,2) THEN 3.0
       WHEN route_type = 3        THEN 1.0
       ELSE 0.5 END
), 0)
FROM transit_stops
WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $3)
```

Update `EXPECTED["transit"]` in `weights.py` from `5` to `5.0` (float, representing ~5 weighted transit points as the "expected" score).

---

## Fix 6 — Violent vs. property crime split

**Where:** `api/db/queries.py`, `api/scoring/weights.py`, `api/scoring/engine.py`, `api/routers/scan.py`, `tools/score_fsa.py`

### Schema note
The `crime_stats` table uses `incident_type TEXT` (not `crime_type`). Pattern matching with ILIKE:
- **Violent:** `incident_type` ILIKE any of `'%assault%'`, `'%robbery%'`, `'%homicide%'`
- **Property:** `incident_type` ILIKE any of `'%theft%'`, `'%break%'`, `'%vehicle%'`

### New queries
Replace `get_crime_rate()` with two functions:
- `get_violent_crime_rate(conn, fsa) → float` — max_rate 2000/100k
- `get_property_crime_rate(conn, fsa) → float` — max_rate 8000/100k

Both fall back to a mid-range default if no data (`800.0` violent, `4000.0` property).

### Sub-weights in `weights.py`
```python
CRIME_WEIGHTS: dict[str, dict[str, float]] = {
    "family":  {"violent": 0.80, "property": 0.20},
    "solo":    {"violent": 0.40, "property": 0.60},
    "couple":  {"violent": 0.40, "property": 0.60},
    "retiree": {"violent": 0.80, "property": 0.20},
}
```

### Scoring
`engine.py` gets a new helper:
```python
def combined_crime_score(violent_rate, property_rate, persona) -> int:
    v = invert_crime_score(violent_rate, max_rate=2000)
    p = invert_crime_score(property_rate, max_rate=8000)
    cw = CRIME_WEIGHTS[persona]
    return round(cw["violent"] * v + cw["property"] * p)
```

### Impact on scan.py and score_fsa.py
- `raw_counts["safety"]` becomes a tuple `(violent_rate, property_rate)`
- `scan.py` calls `combined_crime_score(violent, property, persona)` instead of `invert_crime_score`
- `score_fsa.py` computes safety score per persona (not once for all), so `safety_score` stored in `fsa_scores` becomes the **family** persona's score as the canonical stored value (most conservative); persona scores still correctly combine all categories with persona-specific crime weights
- Annotation in scan.py updated to show both sub-scores: "Violent: X · Property: Y"

---

## Fix 4 — Multi-band radius scoring

**Where:** `api/db/queries.py`, `tools/score_fsa.py`

**Applies to:** `groceries`, `parks`, `childcare` only.

Add `RADII_BANDS` dict to `queries.py` alongside existing `RADII`:
```python
RADII_BANDS: dict[str, list[tuple[int, float]]] = {
    "groceries": [(300, 1.0), (600, 0.6), (800, 0.3)],
    "parks":     [(300, 1.0), (600, 0.6), (1000, 0.3)],
    "childcare": [(500, 1.0), (750, 0.6), (1000, 0.3)],
}
```

New function `count_pois_multiband(conn, lat, lng, category) → float`:
Uses `NOT ST_DWithin(inner_radius)` to avoid double-counting between bands.
Returns weighted float fed into `log_score()`.

Update `get_all_category_scores()` and `score_fsa.py:fetch_raw_counts()` to use multiband for these 3 categories.

---

## Execution Order

1. Fix 1 (`engine.py`, `score_fsa.py`) — rename + log formula
2. Fix 5 (`score_fsa.py`) — percentile normalisation pass
3. Fix 2 (`queries.py` + `score_fsa.py`) — distance-weighted SQL
4. Fix 3 (`queries.py`, `weights.py`) — transit tier weighting
5. Fix 6 (`queries.py`, `weights.py`, `engine.py`, `scan.py`, `score_fsa.py`) — crime split
6. Fix 4 (`queries.py`, `score_fsa.py`) — multi-band radius

---

## Files Changed Summary

| Fix | Files |
|-----|-------|
| 1   | `api/scoring/engine.py`, `tools/score_fsa.py`, `api/routers/scan.py` |
| 5   | `tools/score_fsa.py` |
| 2   | `api/db/queries.py`, `tools/score_fsa.py` |
| 3   | `api/db/queries.py`, `api/scoring/weights.py` |
| 6   | `api/db/queries.py`, `api/scoring/weights.py`, `api/scoring/engine.py`, `api/routers/scan.py`, `tools/score_fsa.py` |
| 4   | `api/db/queries.py`, `tools/score_fsa.py` |

**Not changed:** `schema.sql`, `frontend/`, `api/routers/picks.py`, `overall_score` column/field.

---

## Out of Scope

- Fix 7 (balanced score / rename overall_score) — dropped per user decision
- No frontend changes required
- No schema migrations required
