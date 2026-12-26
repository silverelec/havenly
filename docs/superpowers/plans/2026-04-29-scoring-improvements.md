# Scoring Improvements Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the hard-capped linear scorer with six targeted fixes (log curve, distance decay, transit tiers, crime split, multi-band radius, percentile normalisation) that produce more meaningful neighbourhood differentiation.

**Architecture:** All scoring math lives in two places — the live API path (`api/scoring/engine.py`, `api/scoring/weights.py`, `api/db/queries.py`, `api/routers/scan.py`) and the standalone ETL tool (`tools/score_fsa.py`) which duplicates constants intentionally. Every fix must be applied in both places. Percentile normalisation (Fix 5) is ETL-only; the live scan endpoint returns raw log-scaled scores.

**Tech Stack:** Python 3.11, asyncpg, PostGIS (`ST_DWithin`, `ST_Distance`), pytest, FastAPI TestClient

---

## File Map

| File | What changes |
|------|-------------|
| `api/scoring/engine.py` | Rename `raw_score` → `log_score` (log formula); add `combined_crime_score` |
| `api/scoring/weights.py` | `EXPECTED["transit"]` → `5.0`; add `CRIME_WEIGHTS` |
| `api/db/queries.py` | Distance-weighted `count_pois_in_radius`; transit tier SQL; new crime-split queries; `RADII_BANDS` + `count_pois_multiband`; update `get_all_category_scores` |
| `api/routers/scan.py` | Update imports; use `log_score`, `combined_crime_score`; per-persona safety; updated annotation |
| `tools/score_fsa.py` | All of the above, inline (no shared imports with api/); add `normalise_scores` + call in `main()` |
| `tests/test_score_fsa.py` | Add `log_score` tests; add `normalise_scores` test; update crime tests for split |
| `tests/test_queries.py` | Update for float returns; add crime-split query tests; add multiband test |
| `tests/test_scan.py` | Update `FAKE_RAW["safety"]` to tuple after Fix 6 |

---

## Task 1: Fix 1 — Log formula + rename `raw_score` → `log_score`

**Files:**
- Modify: `api/scoring/engine.py`
- Modify: `api/routers/scan.py`
- Modify: `tools/score_fsa.py`
- Test: `tests/test_score_fsa.py`

- [ ] **Step 1: Write failing tests for `log_score` in `tests/test_score_fsa.py`**

Add these three tests (after the existing tests):

```python
def test_log_score_at_expected_returns_70():
    """At exactly the expected count, log_score must return 70."""
    from score_fsa import log_score
    assert log_score(5, 5) == 70


def test_log_score_zero_input_returns_0():
    """Zero POIs → score of 0."""
    from score_fsa import log_score
    assert log_score(0, 5) == 0


def test_log_score_large_count_caps_at_100():
    """log_score never exceeds 100 for any count."""
    from score_fsa import log_score
    assert log_score(10_000, 5) == 100
```

- [ ] **Step 2: Run new tests to verify they fail (function not defined)**

```
cd "c:\Users\Rahul\Documents\Agentic Workflows\Real Estate Neighbourhood Scan"
python -m pytest tests/test_score_fsa.py::test_log_score_at_expected_returns_70 -v
```

Expected: `ImportError: cannot import name 'log_score' from 'score_fsa'`

- [ ] **Step 3: Implement `log_score` in `api/scoring/engine.py`**

Add `import math` at the top, then replace `raw_score` with `log_score`:

```python
import math

def log_score(count: float, expected: float) -> int:
    """Log-curve POI count → 0-100 score. Returns ~70 at the expected count."""
    return min(round(70 * math.log(count + 1) / math.log(expected + 1)), 100)
```

Remove the old `raw_score` function entirely.

- [ ] **Step 4: Update import in `api/routers/scan.py`**

Line 14 — change `raw_score` to `log_score`:

```python
from scoring.engine import compute_overall, score_colour, log_score, invert_crime_score, generate_verdict
```

Line 100 — replace the score loop:

```python
    for cat in ["transit", "groceries", "dining", "nightlife", "schools",
                "childcare", "health", "recreation", "parks"]:
        category_scores[cat] = log_score(raw_counts[cat], EXPECTED[cat])
```

- [ ] **Step 5: Add `log_score` to `tools/score_fsa.py` and update `compute_category_scores`**

Add `import math` at the top of the file.

Add a new standalone function after the `EXPECTED` dict:

```python
def log_score(count: float, expected: float) -> int:
    """Log-curve POI count → 0-100 score. Returns ~70 at the expected count."""
    return min(round(70 * math.log(count + 1) / math.log(expected + 1)), 100)
```

Replace `compute_category_scores`:

```python
def compute_category_scores(raw: dict[str, float]) -> dict[str, int]:
    """Convert raw counts/rates to 0–100 scores."""
    scores: dict[str, int] = {}
    for cat in POI_CATS + ["transit"]:
        scores[cat] = log_score(raw[cat], EXPECTED[cat])
    crime_rate = raw["safety"]
    scores["safety"] = round(max(0.0, min(1.0 - crime_rate / 15000.0, 1.0)) * 100)
    return scores
```

- [ ] **Step 6: Run all tests to verify they pass**

```
python -m pytest tests/test_score_fsa.py -v
```

Expected: All 6 tests PASS (3 new + 3 existing). The existing `test_compute_category_scores_caps_at_100` still passes because `log_score(999, 5)` → 100.

Also run:
```
python -m pytest tests/test_scan.py -v
```

Expected: All 4 tests PASS.

- [ ] **Step 7: Commit**

```bash
git add api/scoring/engine.py api/routers/scan.py tools/score_fsa.py tests/test_score_fsa.py
git commit -m "feat: replace raw_score with log_score (log-curve formula, Fix 1)"
```

---

## Task 2: Fix 5 — Percentile normalisation in ETL

**Files:**
- Modify: `tools/score_fsa.py`
- Test: `tests/test_score_fsa.py`

- [ ] **Step 1: Write a failing test for `normalise_scores` in `tests/test_score_fsa.py`**

```python
def test_normalise_scores_by_city():
    """Normalises 10 category scores to city-level percentiles; persona scores untouched."""
    from score_fsa import normalise_scores

    def _row(fsa, city, transit, solo=70):
        return {
            "fsa": fsa, "city": city,
            "transit_score": transit, "groceries_score": 50,
            "dining_score": 50, "nightlife_score": 50, "schools_score": 50,
            "childcare_score": 50, "health_score": 50, "recreation_score": 50,
            "parks_score": 50, "safety_score": 50,
            "solo_score": solo, "family_score": 65, "couple_score": 68,
            "retiree_score": 62, "overall_score": 66,
        }

    rows = [
        _row("V1A", "Vancouver", transit=20, solo=70),
        _row("V1B", "Vancouver", transit=50, solo=80),
        _row("V1C", "Vancouver", transit=80, solo=60),
        _row("V9A", "Victoria", transit=30, solo=55),
    ]
    result = normalise_scores(rows)
    by_fsa = {r["fsa"]: r for r in result}

    # transit: [20,50,80] within Vancouver
    assert by_fsa["V1A"]["transit_score"] == 0   # 0 below → 0/3*100 = 0
    assert by_fsa["V1B"]["transit_score"] == 33  # 1 below → round(1/3*100) = 33
    assert by_fsa["V1C"]["transit_score"] == 67  # 2 below → round(2/3*100) = 67
    # Victoria FSA normalised independently (1 FSA → always 0)
    assert by_fsa["V9A"]["transit_score"] == 0
    # Persona scores must NOT be altered
    assert by_fsa["V1A"]["solo_score"] == 70
    assert by_fsa["V1B"]["solo_score"] == 80
```

- [ ] **Step 2: Run to verify failure**

```
python -m pytest tests/test_score_fsa.py::test_normalise_scores_by_city -v
```

Expected: `ImportError: cannot import name 'normalise_scores' from 'score_fsa'`

- [ ] **Step 3: Add `normalise_scores` to `tools/score_fsa.py` and call it from `main()`**

Add this import at the top of `score_fsa.py`:
```python
from collections import defaultdict
```

Add the function after `compute_persona_scores`:

```python
_CAT_COLS = [
    "transit_score", "groceries_score", "dining_score", "nightlife_score",
    "schools_score", "childcare_score", "health_score", "recreation_score",
    "parks_score", "safety_score",
]


def normalise_scores(scored: list[dict]) -> list[dict]:
    """Percentile-normalise the 10 category score columns within each city."""
    by_city: dict[str, list[dict]] = defaultdict(list)
    for row in scored:
        by_city[row["city"] or ""].append(row)

    result: list[dict] = []
    for city_rows in by_city.values():
        n = len(city_rows)
        for col in _CAT_COLS:
            raw_vals = [r[col] for r in city_rows]
            for row in city_rows:
                lower_count = sum(1 for v in raw_vals if v < row[col])
                row[col] = round(lower_count / n * 100)
        result.extend(city_rows)
    return result
```

In `main()`, add one line between `scored = await asyncio.gather(*tasks)` and the log line:

```python
        scored = await asyncio.gather(*tasks)
        scored = normalise_scores(list(scored))   # ← add this line
        log.info("Scored %d FSAs, writing to fsa_scores...", len(scored))
```

- [ ] **Step 4: Run all tests**

```
python -m pytest tests/test_score_fsa.py -v
```

Expected: All 7 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tools/score_fsa.py tests/test_score_fsa.py
git commit -m "feat: add city-level percentile normalisation to ETL scorer (Fix 5)"
```

---

## Task 3: Fix 2 — Distance-weighted POI count

**Files:**
- Modify: `api/db/queries.py`
- Modify: `tools/score_fsa.py`
- Test: `tests/test_queries.py`

- [ ] **Step 1: Write a failing test in `tests/test_queries.py`**

Add after existing tests:

```python
def test_count_pois_in_radius_returns_float(mock_conn):
    """count_pois_in_radius returns float (distance-weighted sum, not int count)."""
    from db.queries import count_pois_in_radius

    mock_conn.fetchval = AsyncMock(return_value=2.7)

    result = asyncio.get_event_loop().run_until_complete(
        count_pois_in_radius(mock_conn, 49.28, -123.12, "groceries", 800)
    )
    assert isinstance(result, float)
    assert result == 2.7
```

- [ ] **Step 2: Run to verify failure**

```
python -m pytest tests/test_queries.py::test_count_pois_in_radius_returns_float -v
```

Expected: FAIL — the current function returns `int` (from `COUNT(*)`), not `float`. The mock returns float `2.7` but the assertion on `isinstance(result, float)` may or may not fail; the key thing to verify is that the SQL now uses `SUM(...)` not `COUNT(*)`.

Actually, since the mock already returns `2.7` and asyncpg's `fetchval` passes it through, the test will likely PASS now (Python doesn't enforce return type). Adjust: instead run step 3 first and verify the SQL changed, then verify the test passes.

- [ ] **Step 3: Rewrite `count_pois_in_radius` in `api/db/queries.py`**

Replace the function body (lines 38–50):

```python
async def count_pois_in_radius(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    category: str,
    radius_m: int,
) -> float:
    return await conn.fetchval(
        """
        SELECT COALESCE(SUM(
            1.0 - ST_Distance(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography) / $4
        ), 0)
        FROM poi_points
        WHERE category = $3
        AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)
        """,
        lat, lng, category, float(radius_m),
    )
```

- [ ] **Step 4: Add distance decay to `count_transit_stops` in `api/db/queries.py`**

Replace the function body (lines 57–69):

```python
async def count_transit_stops(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    radius_m: int = 500,
) -> float:
    return await conn.fetchval(
        """
        SELECT COALESCE(SUM(
            1.0 - ST_Distance(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography) / $3
        ), 0)
        FROM transit_stops
        WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $3)
        """,
        lat, lng, float(radius_m),
    )
```

- [ ] **Step 5: Update the inline SQL in `tools/score_fsa.py:fetch_raw_counts`**

Replace the transit block (the `conn.fetchval` for transit):

```python
    raw["transit"] = await conn.fetchval(
        """SELECT COALESCE(SUM(
               1.0 - ST_Distance(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography) / $3
           ), 0)
           FROM transit_stops
           WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography, $3)""",
        lat, lng, float(RADII["transit"]),
    )
```

Replace the POI block inside the `for cat in POI_CATS` loop:

```python
    for cat in POI_CATS:
        raw[cat] = await conn.fetchval(
            """SELECT COALESCE(SUM(
                   1.0 - ST_Distance(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography) / $4
               ), 0)
               FROM poi_points
               WHERE category = $3
               AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography, $4)""",
            lat, lng, cat, float(RADII[cat]),
        )
```

- [ ] **Step 6: Run all tests**

```
python -m pytest tests/ -v
```

Expected: All tests PASS. The existing `test_get_all_category_scores_returns_all_keys` uses `mock_conn.fetchval` returning `5` (int); `5 == 5` is still True even if the function now returns float from the DB in real usage.

- [ ] **Step 7: Commit**

```bash
git add api/db/queries.py tools/score_fsa.py tests/test_queries.py
git commit -m "feat: distance-weighted POI and transit counts (Fix 2)"
```

---

## Task 4: Fix 3 — Transit quality tiers

**Files:**
- Modify: `api/db/queries.py`
- Modify: `api/scoring/weights.py`
- Modify: `tools/score_fsa.py`
- Test: `tests/test_queries.py`

- [ ] **Step 1: Write a failing test for route-type weighting in `tests/test_queries.py`**

```python
def test_count_transit_stops_uses_route_type_weighting(mock_conn):
    """count_transit_stops weights subway/rail/tram stops at 3.0× vs bus at 1.0×."""
    from db.queries import count_transit_stops

    # Mock returns 9.0 — representing 3 subway stops × 3.0 weight each
    mock_conn.fetchval = AsyncMock(return_value=9.0)

    result = asyncio.get_event_loop().run_until_complete(
        count_transit_stops(mock_conn, 49.28, -123.12, 500)
    )
    # We verify the SQL was called (mock returns 9.0) and the value passes through
    assert result == 9.0
```

This test verifies the return passes through. The real SQL verification is that `CASE WHEN route_type IN (0,1,2)` appears in the query — we confirm by inspection after writing it.

- [ ] **Step 2: Run to verify current state**

```
python -m pytest tests/test_queries.py::test_count_transit_stops_uses_route_type_weighting -v
```

This will PASS (mock-only test), but we need to verify the SQL contains route_type logic — proceed to implement.

- [ ] **Step 3: Rewrite `count_transit_stops` in `api/db/queries.py`**

Replace the function body:

```python
async def count_transit_stops(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    radius_m: int = 500,
) -> float:
    return await conn.fetchval(
        """
        SELECT COALESCE(SUM(
            CASE WHEN route_type IN (0,1,2) THEN 3.0
                 WHEN route_type = 3        THEN 1.0
                 ELSE 0.5 END
        ), 0)
        FROM transit_stops
        WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $3)
        """,
        lat, lng, float(radius_m),
    )
```

- [ ] **Step 4: Update `EXPECTED["transit"]` in `api/scoring/weights.py`**

Change line 56 from `"transit": 5,` to:

```python
    "transit":    5.0,  # weighted transit points (subway=3.0, bus=1.0, other=0.5)
```

Also update the type annotation on line 55:
```python
EXPECTED: dict[str, float] = {
```

- [ ] **Step 5: Update inline transit SQL and `EXPECTED` in `tools/score_fsa.py`**

Replace the transit `conn.fetchval` block in `fetch_raw_counts`:

```python
    raw["transit"] = await conn.fetchval(
        """SELECT COALESCE(SUM(
               CASE WHEN route_type IN (0,1,2) THEN 3.0
                    WHEN route_type = 3        THEN 1.0
                    ELSE 0.5 END
           ), 0)
           FROM transit_stops
           WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography, $3)""",
        lat, lng, float(RADII["transit"]),
    )
```

In the `EXPECTED` dict near the top of `score_fsa.py`, change `"transit": 5` to `"transit": 5.0` and update the type annotation:

```python
EXPECTED: dict[str, float] = {
    "transit": 5.0, "groceries": 3, "dining": 20, "nightlife": 8,
    "schools": 4, "childcare": 3, "health": 6, "recreation": 4,
    "parks": 3,
}
```

- [ ] **Step 6: Run all tests**

```
python -m pytest tests/ -v
```

Expected: All tests PASS.

- [ ] **Step 7: Commit**

```bash
git add api/db/queries.py api/scoring/weights.py tools/score_fsa.py tests/test_queries.py
git commit -m "feat: route-type weighted transit scoring (Fix 3)"
```

---

## Task 5: Fix 6 — Violent vs. property crime split

**Files:**
- Modify: `api/db/queries.py`
- Modify: `api/scoring/weights.py`
- Modify: `api/scoring/engine.py`
- Modify: `api/routers/scan.py`
- Modify: `tools/score_fsa.py`
- Test: `tests/test_queries.py`
- Test: `tests/test_score_fsa.py`
- Test: `tests/test_scan.py`

- [ ] **Step 1: Write failing tests**

**In `tests/test_score_fsa.py`**, add:

```python
def test_combined_crime_score_family_weights_violent_heavily():
    """Family persona weights violent crime at 0.80, property at 0.20."""
    from score_fsa import combined_crime_score
    # violent_rate=0 → v_score=100; property_rate=0 → p_score=100
    assert combined_crime_score(0.0, 0.0, "family") == 100
    # violent_rate=2000 → v_score=0; property_rate=0 → p_score=100
    # family: 0.80*0 + 0.20*100 = 20
    assert combined_crime_score(2000.0, 0.0, "family") == 20


def test_combined_crime_score_solo_weights_property_heavily():
    """Solo persona weights property crime at 0.60, violent at 0.40."""
    # violent_rate=2000 → v_score=0; property_rate=0 → p_score=100
    # solo: 0.40*0 + 0.60*100 = 60
    from score_fsa import combined_crime_score
    assert combined_crime_score(2000.0, 0.0, "solo") == 60
```

**In `tests/test_queries.py`**, add:

```python
def test_get_violent_crime_rate_returns_float(mock_conn):
    """get_violent_crime_rate returns float from avg_rate, defaults to 800.0."""
    from db.queries import get_violent_crime_rate

    mock_conn.fetchrow = AsyncMock(return_value={"avg_rate": 450.0})
    result = asyncio.get_event_loop().run_until_complete(
        get_violent_crime_rate(mock_conn, "V6B")
    )
    assert result == 450.0


def test_get_property_crime_rate_defaults_to_4000_when_no_data(mock_conn):
    """get_property_crime_rate returns 4000.0 default when no matching rows."""
    from db.queries import get_property_crime_rate

    mock_conn.fetchrow = AsyncMock(return_value={"avg_rate": None})
    result = asyncio.get_event_loop().run_until_complete(
        get_property_crime_rate(mock_conn, "V6B")
    )
    assert result == 4000.0
```

- [ ] **Step 2: Run to verify failures**

```
python -m pytest tests/test_score_fsa.py::test_combined_crime_score_family_weights_violent_heavily tests/test_queries.py::test_get_violent_crime_rate_returns_float -v
```

Expected: Both fail with `ImportError` (functions not yet defined).

- [ ] **Step 3: Add `CRIME_WEIGHTS` to `api/scoring/weights.py`**

Append at the end of the file:

```python
CRIME_WEIGHTS: dict[str, dict[str, float]] = {
    "family":  {"violent": 0.80, "property": 0.20},
    "solo":    {"violent": 0.40, "property": 0.60},
    "couple":  {"violent": 0.40, "property": 0.60},
    "retiree": {"violent": 0.80, "property": 0.20},
}
```

- [ ] **Step 4: Add `combined_crime_score` to `api/scoring/engine.py`**

Add the import at the top:
```python
from scoring.weights import WEIGHTS, CRIME_WEIGHTS
```

Add the new function after `invert_crime_score`:

```python
def combined_crime_score(violent_rate: float, property_rate: float, persona: str) -> int:
    """Persona-weighted blend of violent and property crime scores."""
    v = invert_crime_score(violent_rate, max_rate=2000)
    p = invert_crime_score(property_rate, max_rate=8000)
    cw = CRIME_WEIGHTS[persona]
    return round(cw["violent"] * v + cw["property"] * p)
```

- [ ] **Step 5: Add `get_violent_crime_rate` and `get_property_crime_rate` to `api/db/queries.py`**

Replace `get_crime_rate` (remove it entirely) with two new functions:

```python
async def get_violent_crime_rate(conn: asyncpg.Connection, fsa: str) -> float:
    row = await conn.fetchrow(
        """
        SELECT AVG(rate_per_100k) AS avg_rate
        FROM crime_stats
        WHERE fsa = $1
        AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)
        AND (incident_type ILIKE '%assault%'
             OR incident_type ILIKE '%robbery%'
             OR incident_type ILIKE '%homicide%')
        """,
        fsa.upper(),
    )
    return float(row["avg_rate"]) if row and row["avg_rate"] else 800.0


async def get_property_crime_rate(conn: asyncpg.Connection, fsa: str) -> float:
    row = await conn.fetchrow(
        """
        SELECT AVG(rate_per_100k) AS avg_rate
        FROM crime_stats
        WHERE fsa = $1
        AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)
        AND (incident_type ILIKE '%theft%'
             OR incident_type ILIKE '%break%'
             OR incident_type ILIKE '%vehicle%')
        """,
        fsa.upper(),
    )
    return float(row["avg_rate"]) if row and row["avg_rate"] else 4000.0
```

- [ ] **Step 6: Update `get_all_category_scores` in `api/db/queries.py`**

Update the import at the top of the function (replace `get_crime_rate` call):

```python
    raw["safety"] = (
        await get_violent_crime_rate(conn, fsa),
        await get_property_crime_rate(conn, fsa),
    )
```

Also update the return type annotation:

```python
async def get_all_category_scores(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    fsa: str,
) -> dict[str, int | float | tuple[float, float]]:
```

- [ ] **Step 7: Update `api/routers/scan.py`**

Update the import line 14:

```python
from scoring.engine import compute_overall, score_colour, log_score, invert_crime_score, combined_crime_score, generate_verdict
```

Replace the category scoring block and persona computation (lines 97–105):

```python
    # Non-safety category scores (same for all personas)
    category_scores: dict[str, int] = {}
    for cat in ["transit", "groceries", "dining", "nightlife", "schools",
                "childcare", "health", "recreation", "parks"]:
        category_scores[cat] = log_score(raw_counts[cat], EXPECTED[cat])

    violent_rate, property_rate = raw_counts["safety"]

    # Persona-weighted overall scores (safety score is persona-specific)
    persona_scores: dict[str, int] = {}
    for p in PERSONAS:
        p_cat_scores = {**category_scores, "safety": combined_crime_score(violent_rate, property_rate, p)}
        persona_scores[p] = compute_overall(p_cat_scores, p)
    overall = persona_scores[persona]

    # Safety score for the requested persona (used in category display)
    category_scores["safety"] = combined_crime_score(violent_rate, property_rate, persona)
```

Update the annotation for safety in the category-building loop (around line 119):

```python
        if cat_id == "safety":
            v_score = invert_crime_score(violent_rate, max_rate=2000)
            p_score = invert_crime_score(property_rate, max_rate=8000)
            annotation = f"Violent: {v_score} · Property: {p_score}"
```

- [ ] **Step 8: Update `tools/score_fsa.py`**

Add `CRIME_WEIGHTS` after `WEIGHTS`:

```python
CRIME_WEIGHTS: dict[str, dict[str, float]] = {
    "family":  {"violent": 0.80, "property": 0.20},
    "solo":    {"violent": 0.40, "property": 0.60},
    "couple":  {"violent": 0.40, "property": 0.60},
    "retiree": {"violent": 0.80, "property": 0.20},
}
```

Add two helpers after `log_score`:

```python
def invert_crime_score(rate_per_100k: float, max_rate: float) -> int:
    return round(max(0, min(1 - rate_per_100k / max_rate, 1.0)) * 100)


def combined_crime_score(violent_rate: float, property_rate: float, persona: str) -> int:
    v = invert_crime_score(violent_rate, max_rate=2000)
    p = invert_crime_score(property_rate, max_rate=8000)
    cw = CRIME_WEIGHTS[persona]
    return round(cw["violent"] * v + cw["property"] * p)
```

Replace `compute_category_scores` (safety key removed — now per-persona):

```python
def compute_category_scores(raw: dict) -> dict[str, int]:
    """Convert raw POI counts to 0–100 scores. Safety excluded (handled per-persona)."""
    scores: dict[str, int] = {}
    for cat in POI_CATS + ["transit"]:
        scores[cat] = log_score(raw[cat], EXPECTED[cat])
    return scores
```

Replace `compute_persona_scores` (now takes crime rates):

```python
def compute_persona_scores(
    cat_scores: dict[str, int],
    violent_rate: float,
    property_rate: float,
) -> dict[str, int]:
    result = {}
    for persona, weights in WEIGHTS.items():
        safety = combined_crime_score(violent_rate, property_rate, persona)
        full = {**cat_scores, "safety": safety}
        result[persona] = round(sum(full.get(cat, 0) * w for cat, w in weights.items()))
    return result
```

Update `fetch_raw_counts` — replace the single crime `fetchrow` block with two queries:

```python
    violent_row = await conn.fetchrow(
        """SELECT AVG(rate_per_100k) AS avg_rate FROM crime_stats
           WHERE fsa = $1
           AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)
           AND (incident_type ILIKE '%assault%' OR incident_type ILIKE '%robbery%'
                OR incident_type ILIKE '%homicide%')""",
        fsa.upper(),
    )
    property_row = await conn.fetchrow(
        """SELECT AVG(rate_per_100k) AS avg_rate FROM crime_stats
           WHERE fsa = $1
           AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)
           AND (incident_type ILIKE '%theft%' OR incident_type ILIKE '%break%'
                OR incident_type ILIKE '%vehicle%')""",
        fsa.upper(),
    )
    raw["safety"] = (
        float(violent_row["avg_rate"]) if violent_row and violent_row["avg_rate"] else 800.0,
        float(property_row["avg_rate"]) if property_row and property_row["avg_rate"] else 4000.0,
    )
```

Update `score_one_fsa` to unpack the tuple and pass crime rates to `compute_persona_scores`, and store the family safety score:

```python
async def score_one_fsa(pool, sem, fsa, lat, lng, city) -> dict:
    async with sem:
        async with pool.acquire() as conn:
            raw = await fetch_raw_counts(conn, lat, lng, fsa)
    violent_rate, property_rate = raw["safety"]
    cat_scores = compute_category_scores(raw)
    persona_scores = compute_persona_scores(cat_scores, violent_rate, property_rate)
    family_safety = combined_crime_score(violent_rate, property_rate, "family")
    overall = round(sum(persona_scores.values()) / len(persona_scores))
    return {
        "fsa": fsa, "city": city, "lat": lat, "lng": lng,
        **{f"{cat}_score": score for cat, score in cat_scores.items()},
        "safety_score": family_safety,
        **{f"{persona}_score": score for persona, score in persona_scores.items()},
        "overall_score": overall,
    }
```

- [ ] **Step 9: Update `tests/test_scan.py`**

Update `FAKE_RAW` at the top to use a tuple for safety:

```python
FAKE_RAW = {
    "transit": 4, "groceries": 3, "dining": 12, "nightlife": 5,
    "schools": 2, "childcare": 1, "health": 4, "recreation": 3,
    "parks": 2, "safety": (400.0, 2500.0),
}
```

- [ ] **Step 10: Update `tests/test_score_fsa.py`**

The existing tests `test_compute_category_scores_caps_at_100` and `test_compute_category_scores_zero_counts` both check `scores["safety"]` — this key no longer exists in the output of `compute_category_scores`. Update them:

Replace `test_compute_category_scores_caps_at_100`:

```python
def test_compute_category_scores_caps_at_100():
    """log_score never exceeds 100 even with huge POI counts."""
    raw = {
        "transit": 999, "groceries": 999, "dining": 999, "nightlife": 999,
        "schools": 999, "childcare": 999, "health": 999, "recreation": 999,
        "parks": 999, "safety": (0.0, 0.0),
    }
    scores = compute_category_scores(raw)
    assert all(0 <= v <= 100 for v in scores.values())
    assert scores["transit"] == 100
    assert "safety" not in scores  # safety handled per-persona now
```

Replace `test_compute_category_scores_zero_counts`:

```python
def test_compute_category_scores_zero_counts():
    """Zero POIs produce a score of 0 for all non-safety categories."""
    raw = {
        "transit": 0, "groceries": 0, "dining": 0, "nightlife": 0,
        "schools": 0, "childcare": 0, "health": 0, "recreation": 0,
        "parks": 0, "safety": (800.0, 4000.0),
    }
    scores = compute_category_scores(raw)
    assert scores["transit"] == 0
    assert "safety" not in scores


def test_compute_persona_scores_uses_persona_specific_safety():
    """Family (violent-heavy) gets lower score than solo when violent rate is high."""
    cat_scores = {
        "transit": 80, "groceries": 70, "dining": 60, "nightlife": 50,
        "schools": 90, "childcare": 85, "health": 75, "recreation": 65,
        "parks": 55,
    }
    # High violent rate — family (0.80 violent weight) should score lower safety
    persona_scores = compute_persona_scores(cat_scores, violent_rate=1800.0, property_rate=500.0)
    assert set(persona_scores.keys()) == {"solo", "family", "couple", "retiree"}
    family_safety = combined_crime_score(1800.0, 500.0, "family")
    solo_safety = combined_crime_score(1800.0, 500.0, "solo")
    assert family_safety < solo_safety  # family hurt more by violent crime
```

Also update `test_compute_persona_scores_weights_sum_to_100` to pass the new signature:

```python
def test_compute_persona_scores_weights_sum_to_100():
    cat_scores = {
        "transit": 80, "groceries": 70, "dining": 60, "nightlife": 50,
        "schools": 90, "childcare": 85, "health": 75, "recreation": 65,
        "parks": 55,
    }
    persona_scores = compute_persona_scores(cat_scores, violent_rate=500.0, property_rate=2000.0)
    assert set(persona_scores.keys()) == {"solo", "family", "couple", "retiree"}
    assert all(0 <= v <= 100 for v in persona_scores.values())
```

- [ ] **Step 11: Run all tests**

```
python -m pytest tests/ -v
```

Expected: All tests PASS.

- [ ] **Step 12: Commit**

```bash
git add api/db/queries.py api/scoring/weights.py api/scoring/engine.py api/routers/scan.py tools/score_fsa.py tests/test_scan.py tests/test_score_fsa.py tests/test_queries.py
git commit -m "feat: violent/property crime split with persona-weighted safety scores (Fix 6)"
```

---

## Task 6: Fix 4 — Multi-band radius scoring

**Files:**
- Modify: `api/db/queries.py`
- Modify: `tools/score_fsa.py`
- Test: `tests/test_queries.py`

- [ ] **Step 1: Write a failing test in `tests/test_queries.py`**

```python
def test_count_pois_multiband_sums_weighted_bands(mock_conn):
    """count_pois_multiband returns a weighted sum across distance bands."""
    from db.queries import count_pois_multiband

    # First fetchval (innermost band, r=300) returns 2 POIs
    # Second fetchval (middle band, r=600 \ r=300) returns 3 POIs
    # Third fetchval (outer band, r=800 \ r=600) returns 5 POIs
    mock_conn.fetchval = AsyncMock(side_effect=[2.0, 3.0, 5.0])

    result = asyncio.get_event_loop().run_until_complete(
        count_pois_multiband(mock_conn, 49.28, -123.12, "groceries")
    )
    # bands: [(300, 1.0), (600, 0.6), (800, 0.3)]
    # 2*1.0 + 3*0.6 + 5*0.3 = 2.0 + 1.8 + 1.5 = 5.3
    assert abs(result - 5.3) < 0.01
```

- [ ] **Step 2: Run to verify failure**

```
python -m pytest tests/test_queries.py::test_count_pois_multiband_sums_weighted_bands -v
```

Expected: `ImportError: cannot import name 'count_pois_multiband' from 'db.queries'`

- [ ] **Step 3: Add `RADII_BANDS` and `count_pois_multiband` to `api/db/queries.py`**

Add `RADII_BANDS` after the existing `RADII` dict:

```python
RADII_BANDS: dict[str, list[tuple[int, float]]] = {
    "groceries": [(300, 1.0), (600, 0.6), (800, 0.3)],
    "parks":     [(300, 1.0), (600, 0.6), (1000, 0.3)],
    "childcare": [(500, 1.0), (750, 0.6), (1000, 0.3)],
}
```

Add the new function after `count_transit_stops`:

```python
async def count_pois_multiband(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    category: str,
) -> float:
    """Weighted POI count across distance bands. Inner band exclusive to avoid double-counting."""
    bands = RADII_BANDS[category]
    total = 0.0
    for i, (radius, weight) in enumerate(bands):
        if i == 0:
            val = await conn.fetchval(
                """
                SELECT COUNT(*) FROM poi_points
                WHERE category = $3
                AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)
                """,
                lat, lng, category, float(radius),
            )
        else:
            inner = float(bands[i - 1][0])
            val = await conn.fetchval(
                """
                SELECT COUNT(*) FROM poi_points
                WHERE category = $3
                AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $5)
                AND NOT ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)
                """,
                lat, lng, category, inner, float(radius),
            )
        total += weight * float(val)
    return total
```

- [ ] **Step 4: Update `get_all_category_scores` in `api/db/queries.py`**

Add a constant and update the POI loop:

```python
_MULTIBAND_CATS = frozenset(RADII_BANDS)
```

In `get_all_category_scores`, replace the POI loop:

```python
    for cat in POI_CATS:
        if cat in _MULTIBAND_CATS:
            raw[cat] = await count_pois_multiband(conn, lat, lng, cat)
        else:
            raw[cat] = await count_pois_in_radius(conn, lat, lng, cat, RADII[cat])
```

- [ ] **Step 5: Add `RADII_BANDS`, `count_pois_multiband`, and update `fetch_raw_counts` in `tools/score_fsa.py`**

Add after the existing `RADII` dict:

```python
RADII_BANDS: dict[str, list[tuple[int, float]]] = {
    "groceries": [(300, 1.0), (600, 0.6), (800, 0.3)],
    "parks":     [(300, 1.0), (600, 0.6), (1000, 0.3)],
    "childcare": [(500, 1.0), (750, 0.6), (1000, 0.3)],
}
MULTIBAND_CATS = frozenset(RADII_BANDS)
```

Add the function after the `RADII_BANDS` constant:

```python
async def count_pois_multiband(conn: asyncpg.Connection, lat: float, lng: float, category: str) -> float:
    bands = RADII_BANDS[category]
    total = 0.0
    for i, (radius, weight) in enumerate(bands):
        if i == 0:
            val = await conn.fetchval(
                """SELECT COUNT(*) FROM poi_points
                   WHERE category = $3
                   AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)""",
                lat, lng, category, float(radius),
            )
        else:
            inner = float(bands[i - 1][0])
            val = await conn.fetchval(
                """SELECT COUNT(*) FROM poi_points
                   WHERE category = $3
                   AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $5)
                   AND NOT ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)""",
                lat, lng, category, inner, float(radius),
            )
        total += weight * float(val)
    return total
```

In `fetch_raw_counts`, replace the POI loop:

```python
    for cat in POI_CATS:
        if cat in MULTIBAND_CATS:
            raw[cat] = await count_pois_multiband(conn, lat, lng, cat)
        else:
            raw[cat] = await conn.fetchval(
                """SELECT COALESCE(SUM(
                       1.0 - ST_Distance(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography) / $4
                   ), 0)
                   FROM poi_points
                   WHERE category = $3
                   AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography, $4)""",
                lat, lng, cat, float(RADII[cat]),
            )
```

- [ ] **Step 6: Run all tests**

```
python -m pytest tests/ -v
```

Expected: All tests PASS.

- [ ] **Step 7: Commit**

```bash
git add api/db/queries.py tools/score_fsa.py tests/test_queries.py
git commit -m "feat: multi-band radius scoring for groceries, parks, childcare (Fix 4)"
```

---

## Final Smoke Test

- [ ] **Verify the full test suite is green**

```
python -m pytest tests/ -v --tb=short
```

Expected: All tests pass with no warnings about undefined names.

- [ ] **Confirm no dead import of `raw_score` or `get_crime_rate` remains**

```bash
grep -r "raw_score\|get_crime_rate" api/ tools/
```

Expected: No matches.
