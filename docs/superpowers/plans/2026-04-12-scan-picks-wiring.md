# Scan + Picks API Wiring Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire `/api/scan` and `/api/picks` to the live database, backed by a pre-computed `fsa_scores` table populated by a new ETL step.

**Architecture:** A new `score_fsa.py` ETL script runs after `load_to_postgres.py`, scores every FSA centroid against live spatial data, and writes results to `fsa_scores`. `/api/scan` runs on-the-fly queries for user-supplied postal codes with a 24h FSA-level in-memory cache. `/api/picks` is a single indexed SELECT against `fsa_scores`.

**Tech Stack:** Python 3.11, asyncpg, asyncio, FastAPI, PostGIS, pytest, unittest.mock

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `schema.sql` | Modify | Add `fsa_scores` table + 4 persona indexes |
| `tools/requirements.txt` | Modify | Add `asyncpg==0.29.0` |
| `tools/score_fsa.py` | Create | ETL step 6: score all FSA centroids, write to `fsa_scores` |
| `api/db/queries.py` | Modify | Add `get_all_category_scores`, `get_fsa_scores_by_city` |
| `api/routers/scan.py` | Modify | Wire DB queries + in-memory cache, remove 503 |
| `api/routers/picks.py` | Modify | Wire `fsa_scores` query, derive neighbourhood + tags, remove 503 |
| `tests/test_queries.py` | Create | Unit tests for new query functions (mocked asyncpg) |
| `tests/test_scan.py` | Create | Router tests for `/api/scan` (mocked pool) |
| `tests/test_picks.py` | Create | Router tests for `/api/picks` (mocked pool) |
| `tests/test_score_fsa.py` | Create | Unit tests for score_fsa scoring math |

---

## Task 1: Add `fsa_scores` Table to Schema

**Files:**
- Modify: `schema.sql`

- [ ] **Step 1: Append `fsa_scores` DDL to `schema.sql`**

Open `schema.sql` and append after the `crime_stats` block:

```sql
-- ── fsa_scores ────────────────────────────────────────────────────────────────
-- Pre-computed neighbourhood scores per FSA. Written by tools/score_fsa.py
-- after every ETL run. Picked up directly by /api/picks and cached by /api/scan.
CREATE TABLE IF NOT EXISTS fsa_scores (
    fsa              VARCHAR(3)   NOT NULL PRIMARY KEY,
    city             VARCHAR(100),
    lat              FLOAT        NOT NULL,
    lng              FLOAT        NOT NULL,
    transit_score    INT          NOT NULL,
    groceries_score  INT          NOT NULL,
    dining_score     INT          NOT NULL,
    nightlife_score  INT          NOT NULL,
    schools_score    INT          NOT NULL,
    childcare_score  INT          NOT NULL,
    health_score     INT          NOT NULL,
    recreation_score INT          NOT NULL,
    parks_score      INT          NOT NULL,
    safety_score     INT          NOT NULL,
    solo_score       INT          NOT NULL,
    family_score     INT          NOT NULL,
    couple_score     INT          NOT NULL,
    retiree_score    INT          NOT NULL,
    overall_score    INT          NOT NULL,
    computed_at      TIMESTAMP    NOT NULL DEFAULT NOW()
);

-- One index per persona so ORDER BY {persona}_score DESC on a city filter is a single index scan.
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_solo    ON fsa_scores(city, solo_score    DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_family  ON fsa_scores(city, family_score  DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_couple  ON fsa_scores(city, couple_score  DESC);
CREATE INDEX IF NOT EXISTS idx_fsa_scores_city_retiree ON fsa_scores(city, retiree_score DESC);
```

- [ ] **Step 2: Commit**

```bash
git add schema.sql
git commit -m "feat: add fsa_scores table and persona indexes"
```

---

## Task 2: Add `asyncpg` to ETL Requirements

**Files:**
- Modify: `tools/requirements.txt`

- [ ] **Step 1: Add asyncpg**

Current `tools/requirements.txt`:
```
geopandas==0.14.4
requests==2.32.3
psycopg2-binary==2.9.9
python-dotenv==1.0.1
```

Replace with:
```
geopandas==0.14.4
requests==2.32.3
psycopg2-binary==2.9.9
python-dotenv==1.0.1
asyncpg==0.29.0
```

- [ ] **Step 2: Commit**

```bash
git add tools/requirements.txt
git commit -m "feat: add asyncpg to ETL requirements for score_fsa"
```

---

## Task 3: Add `get_all_category_scores` to `queries.py`

**Files:**
- Modify: `api/db/queries.py`
- Create: `tests/test_queries.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_queries.py`:

```python
"""Tests for api/db/queries.py — uses mocked asyncpg connections."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

import asyncio
import pytest
from unittest.mock import AsyncMock, patch
from db.queries import get_all_category_scores


@pytest.fixture
def mock_conn():
    conn = AsyncMock()
    return conn


def test_get_all_category_scores_returns_all_keys(mock_conn):
    """get_all_category_scores returns a dict with all 10 category keys."""
    # transit=3, each POI cat=5, crime=2000.0
    call_count = 0

    async def fake_fetchval(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        # Last call is crime query (returns float)
        if call_count == 10:
            return 2000.0
        return 5

    mock_conn.fetchval = fake_fetchval

    result = asyncio.get_event_loop().run_until_complete(
        get_all_category_scores(mock_conn, 49.28, -123.12, "V6B")
    )

    expected_keys = {
        "transit", "groceries", "dining", "nightlife", "schools",
        "childcare", "health", "recreation", "parks", "safety"
    }
    assert set(result.keys()) == expected_keys
    assert result["transit"] == 5
    assert result["safety"] == 2000.0
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd api && python -m pytest ../tests/test_queries.py::test_get_all_category_scores_returns_all_keys -v
```

Expected: `ImportError: cannot import name 'get_all_category_scores'`

- [ ] **Step 3: Add `get_all_category_scores` to `api/db/queries.py`**

Add `import asyncio` at the top of the imports block (after `import asyncpg`), then append this function after `get_postal_centroid`:

```python
async def get_all_category_scores(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    fsa: str,
) -> dict[str, int | float]:
    """
    Runs all 10 scoring queries sequentially on one connection.
    Returns raw counts (not 0–100 scores) so callers can apply their own scaling.
    Keys: transit, groceries, dining, nightlife, schools, childcare,
          health, recreation, parks, safety (crime rate per 100k).
    """
    POI_CATS = [
        "groceries", "dining", "nightlife", "schools",
        "childcare", "health", "recreation", "parks",
    ]
    raw: dict[str, int | float] = {}
    raw["transit"] = await count_transit_stops(conn, lat, lng, RADII["transit"])
    for cat in POI_CATS:
        raw[cat] = await count_pois_in_radius(conn, lat, lng, CATEGORY_TAGS[cat], RADII[cat])
    raw["safety"] = await get_crime_rate(conn, fsa)
    return raw
```

- [ ] **Step 4: Run test to verify it passes**

```bash
cd api && python -m pytest ../tests/test_queries.py::test_get_all_category_scores_returns_all_keys -v
```

Expected: `PASSED`

- [ ] **Step 5: Commit**

```bash
git add api/db/queries.py tests/test_queries.py
git commit -m "feat: add get_all_category_scores to queries"
```

---

## Task 4: Add `get_fsa_scores_by_city` to `queries.py`

**Files:**
- Modify: `api/db/queries.py`
- Modify: `tests/test_queries.py`

- [ ] **Step 1: Write the failing test**

Append to `tests/test_queries.py`:

```python
from db.queries import get_fsa_scores_by_city


def test_get_fsa_scores_by_city_returns_list(mock_conn):
    """get_fsa_scores_by_city returns a list of dicts ordered by persona score."""
    fake_row = {
        "fsa": "V6B", "city": "Vancouver", "lat": 49.28, "lng": -123.12,
        "transit_score": 90, "groceries_score": 80, "dining_score": 85,
        "nightlife_score": 70, "schools_score": 60, "childcare_score": 55,
        "health_score": 75, "recreation_score": 65, "parks_score": 50,
        "safety_score": 78, "solo_score": 82, "family_score": 68,
        "couple_score": 80, "retiree_score": 72, "overall_score": 76,
        "computed_at": None,
    }
    mock_conn.fetch = AsyncMock(return_value=[fake_row])

    result = asyncio.get_event_loop().run_until_complete(
        get_fsa_scores_by_city(mock_conn, "Vancouver", "solo", limit=5)
    )

    assert len(result) == 1
    assert result[0]["fsa"] == "V6B"
    assert result[0]["solo_score"] == 82


def test_get_fsa_scores_by_city_rejects_invalid_persona(mock_conn):
    """get_fsa_scores_by_city raises ValueError for unknown persona."""
    with pytest.raises(ValueError, match="Invalid persona"):
        asyncio.get_event_loop().run_until_complete(
            get_fsa_scores_by_city(mock_conn, "Vancouver", "hacker'; DROP TABLE--", limit=5)
        )
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd api && python -m pytest ../tests/test_queries.py::test_get_fsa_scores_by_city_returns_list ../tests/test_queries.py::test_get_fsa_scores_by_city_rejects_invalid_persona -v
```

Expected: `ImportError: cannot import name 'get_fsa_scores_by_city'`

- [ ] **Step 3: Add `get_fsa_scores_by_city` to `api/db/queries.py`**

Append after `get_all_category_scores`:

```python
_PERSONA_COLS = {
    "solo":    "solo_score",
    "family":  "family_score",
    "couple":  "couple_score",
    "retiree": "retiree_score",
}


async def get_fsa_scores_by_city(
    conn: asyncpg.Connection,
    city: str,
    persona: str,
    limit: int = 5,
) -> list[dict]:
    """
    Returns top `limit` FSAs in `city` ordered by `persona` score descending.
    Persona is validated against a whitelist before use in the query column name.
    """
    col = _PERSONA_COLS.get(persona)
    if col is None:
        raise ValueError(f"Invalid persona '{persona}'. Choose from: {', '.join(_PERSONA_COLS)}")
    rows = await conn.fetch(
        f"SELECT * FROM fsa_scores WHERE city = $1 ORDER BY {col} DESC LIMIT $2",
        city,
        limit,
    )
    return [dict(r) for r in rows]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd api && python -m pytest ../tests/test_queries.py -v
```

Expected: all 3 tests `PASSED`

- [ ] **Step 5: Commit**

```bash
git add api/db/queries.py tests/test_queries.py
git commit -m "feat: add get_fsa_scores_by_city to queries"
```

---

## Task 5: Create `tools/score_fsa.py`

**Files:**
- Create: `tools/score_fsa.py`
- Create: `tests/test_score_fsa.py`

- [ ] **Step 1: Write tests for scoring math**

Create `tests/test_score_fsa.py`:

```python
"""Unit tests for score_fsa.py scoring math (no DB required)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from score_fsa import compute_category_scores, compute_persona_scores


def test_compute_category_scores_caps_at_100():
    """raw_score never exceeds 100 even with huge POI counts."""
    raw = {
        "transit": 999, "groceries": 999, "dining": 999, "nightlife": 999,
        "schools": 999, "childcare": 999, "health": 999, "recreation": 999,
        "parks": 999, "safety": 0.0,
    }
    scores = compute_category_scores(raw)
    assert all(0 <= v <= 100 for v in scores.values())
    assert scores["transit"] == 100
    assert scores["safety"] == 100  # 0 crime → max safety score


def test_compute_category_scores_zero_counts():
    """Zero POIs and max crime rate produce score of 0."""
    raw = {
        "transit": 0, "groceries": 0, "dining": 0, "nightlife": 0,
        "schools": 0, "childcare": 0, "health": 0, "recreation": 0,
        "parks": 0, "safety": 15000.0,
    }
    scores = compute_category_scores(raw)
    assert scores["transit"] == 0
    assert scores["safety"] == 0


def test_compute_persona_scores_weights_sum_to_100():
    """Persona scores are in 0–100 and reflect persona weights."""
    cat_scores = {
        "transit": 80, "groceries": 70, "dining": 60, "nightlife": 50,
        "schools": 90, "childcare": 85, "health": 75, "recreation": 65,
        "parks": 55, "safety": 70,
    }
    persona_scores = compute_persona_scores(cat_scores)
    assert set(persona_scores.keys()) == {"solo", "family", "couple", "retiree"}
    assert all(0 <= v <= 100 for v in persona_scores.values())
    # family weights schools (0.20) + childcare (0.15) heavily → higher family score
    assert persona_scores["family"] > persona_scores["solo"]
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_score_fsa.py -v
```

Expected: `ModuleNotFoundError: No module named 'score_fsa'`

- [ ] **Step 3: Create `tools/score_fsa.py`**

```python
"""
ETL Step 6: Score all BC FSA centroids and write results to fsa_scores.
Run after load_to_postgres.py.

Usage:
    cd tools && python score_fsa.py
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

load_dotenv(Path(__file__).parent.parent / ".env")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

# ── Scoring constants (mirrors api/scoring/weights.py and api/db/queries.py) ──

WEIGHTS: dict[str, dict[str, float]] = {
    "family":  {"transit": 0.10, "groceries": 0.15, "dining": 0.05, "nightlife": 0.00,
                "schools": 0.20, "childcare": 0.15, "health": 0.10, "recreation": 0.05,
                "parks": 0.10, "safety": 0.10},
    "solo":    {"transit": 0.15, "groceries": 0.10, "dining": 0.20, "nightlife": 0.20,
                "schools": 0.00, "childcare": 0.00, "health": 0.10, "recreation": 0.15,
                "parks": 0.05, "safety": 0.05},
    "couple":  {"transit": 0.15, "groceries": 0.10, "dining": 0.20, "nightlife": 0.15,
                "schools": 0.00, "childcare": 0.00, "health": 0.10, "recreation": 0.15,
                "parks": 0.10, "safety": 0.05},
    "retiree": {"transit": 0.15, "groceries": 0.20, "dining": 0.10, "nightlife": 0.00,
                "schools": 0.00, "childcare": 0.00, "health": 0.25, "recreation": 0.15,
                "parks": 0.05, "safety": 0.10},
}

EXPECTED: dict[str, int] = {
    "transit": 5, "groceries": 3, "dining": 20, "nightlife": 8,
    "schools": 4, "childcare": 3, "health": 6, "recreation": 4,
    "parks": 3,
}

RADII: dict[str, int] = {
    "transit": 500, "groceries": 800, "dining": 500, "nightlife": 500,
    "schools": 1500, "childcare": 1000, "health": 2000, "recreation": 1000, "parks": 1000,
}

CATEGORY_TAGS: dict[str, list[str]] = {
    "groceries":  ["supermarket", "convenience", "pharmacy"],
    "dining":     ["restaurant", "cafe", "fast_food"],
    "nightlife":  ["bar", "nightclub", "cinema", "theatre"],
    "schools":    ["school"],
    "childcare":  ["childcare", "kindergarten"],
    "health":     ["hospital", "clinic", "doctors", "dentist"],
    "recreation": ["fitness_centre", "community_centre", "library", "sports_centre"],
    "parks":      ["park", "nature_reserve", "dog_park"],
}

POI_CATS = ["groceries", "dining", "nightlife", "schools", "childcare", "health", "recreation", "parks"]

# ── Scoring math ──────────────────────────────────────────────────────────────

def compute_category_scores(raw: dict[str, int | float]) -> dict[str, int]:
    """Convert raw counts/rates to 0–100 scores."""
    scores: dict[str, int] = {}
    for cat in POI_CATS + ["transit"]:
        scores[cat] = round(min(raw[cat] / EXPECTED[cat], 1.0) * 100)
    crime_rate = raw["safety"]
    scores["safety"] = round(max(0.0, min(1.0 - crime_rate / 15000.0, 1.0)) * 100)
    return scores


def compute_persona_scores(cat_scores: dict[str, int]) -> dict[str, int]:
    """Compute one weighted score per persona."""
    return {
        persona: round(sum(cat_scores.get(cat, 0) * w for cat, w in weights.items()))
        for persona, weights in WEIGHTS.items()
    }


# ── DB queries ────────────────────────────────────────────────────────────────

async def fetch_raw_counts(conn: asyncpg.Connection, lat: float, lng: float, fsa: str) -> dict:
    """Run all 10 scoring queries sequentially on one connection."""
    raw: dict[str, int | float] = {}
    raw["transit"] = await conn.fetchval(
        """SELECT COUNT(*) FROM transit_stops
           WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography, $3)""",
        lat, lng, RADII["transit"],
    )
    for cat in POI_CATS:
        raw[cat] = await conn.fetchval(
            """SELECT COUNT(*) FROM poi_points
               WHERE category = ANY($3::text[])
               AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography, $4)""",
            lat, lng, CATEGORY_TAGS[cat], RADII[cat],
        )
    row = await conn.fetchrow(
        """SELECT AVG(rate_per_100k) AS avg_rate FROM crime_stats
           WHERE fsa = $1 AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)""",
        fsa.upper(),
    )
    raw["safety"] = float(row["avg_rate"]) if row and row["avg_rate"] else 5000.0
    return raw


# ── Main ──────────────────────────────────────────────────────────────────────

SEMAPHORE_SIZE = 10


async def score_one_fsa(
    pool: asyncpg.Pool,
    sem: asyncio.Semaphore,
    fsa: str,
    lat: float,
    lng: float,
    city: str | None,
) -> dict:
    async with sem:
        async with pool.acquire() as conn:
            raw = await fetch_raw_counts(conn, lat, lng, fsa)
    cat_scores = compute_category_scores(raw)
    persona_scores = compute_persona_scores(cat_scores)
    overall = round(sum(persona_scores.values()) / len(persona_scores))
    return {
        "fsa": fsa, "city": city, "lat": lat, "lng": lng,
        **{f"{cat}_score": score for cat, score in cat_scores.items()},
        **{f"{persona}_score": score for persona, score in persona_scores.items()},
        "overall_score": overall,
    }


async def main() -> None:
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        log.error("DATABASE_URL not set")
        sys.exit(1)

    pool = await asyncpg.create_pool(dsn, min_size=5, max_size=20)

    # Load all distinct FSA centroids
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT DISTINCT ON (fsa) fsa, lat, lng, city FROM postal_centroids ORDER BY fsa"
        )
    log.info("Scoring %d FSAs...", len(rows))

    sem = asyncio.Semaphore(SEMAPHORE_SIZE)
    tasks = [
        score_one_fsa(pool, sem, r["fsa"], r["lat"], r["lng"], r["city"])
        for r in rows
    ]
    scored = await asyncio.gather(*tasks)
    log.info("Scored %d FSAs, writing to fsa_scores...", len(scored))

    # TRUNCATE + INSERT in one transaction (atomic swap)
    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("TRUNCATE TABLE fsa_scores")
            await conn.executemany(
                """INSERT INTO fsa_scores (
                    fsa, city, lat, lng,
                    transit_score, groceries_score, dining_score, nightlife_score,
                    schools_score, childcare_score, health_score, recreation_score,
                    parks_score, safety_score,
                    solo_score, family_score, couple_score, retiree_score,
                    overall_score
                ) VALUES (
                    $1, $2, $3, $4,
                    $5, $6, $7, $8, $9, $10, $11, $12, $13, $14,
                    $15, $16, $17, $18, $19
                )""",
                [
                    (
                        r["fsa"], r["city"], r["lat"], r["lng"],
                        r["transit_score"], r["groceries_score"], r["dining_score"],
                        r["nightlife_score"], r["schools_score"], r["childcare_score"],
                        r["health_score"], r["recreation_score"], r["parks_score"],
                        r["safety_score"], r["solo_score"], r["family_score"],
                        r["couple_score"], r["retiree_score"], r["overall_score"],
                    )
                    for r in scored
                ],
            )
    log.info("fsa_scores updated. %d rows written.", len(scored))
    await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
python -m pytest tests/test_score_fsa.py -v
```

Expected: all 3 tests `PASSED`

- [ ] **Step 5: Commit**

```bash
git add tools/score_fsa.py tests/test_score_fsa.py
git commit -m "feat: add score_fsa ETL script with unit tests"
```

---

## Task 6: Wire `/api/scan`

**Files:**
- Modify: `api/routers/scan.py`
- Create: `tests/test_scan.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_scan.py`:

```python
"""Tests for GET /api/scan."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient


def _make_mock_pool(centroid, raw_counts):
    """Returns a mock asyncpg Pool whose acquired connection returns given data."""
    mock_conn = AsyncMock()
    mock_conn_ctx = AsyncMock()
    mock_conn_ctx.__aenter__ = AsyncMock(return_value=mock_conn)
    mock_conn_ctx.__aexit__ = AsyncMock(return_value=False)

    mock_pool = MagicMock()
    mock_pool.acquire = MagicMock(return_value=mock_conn_ctx)

    # Wire up query return values
    mock_conn.fetchrow = AsyncMock(return_value=centroid)
    # fetchval returns depend on call order — easier to mock get_all_category_scores directly
    return mock_pool, mock_conn


FAKE_CENTROID = {"lat": 49.28, "lng": -123.12, "city": "Vancouver"}
FAKE_RAW = {
    "transit": 4, "groceries": 3, "dining": 12, "nightlife": 5,
    "schools": 2, "childcare": 1, "health": 4, "recreation": 3,
    "parks": 2, "safety": 3000.0,
}


@patch("routers.scan.get_pool")
@patch("routers.scan.get_postal_centroid", new_callable=AsyncMock)
@patch("routers.scan.get_all_category_scores", new_callable=AsyncMock)
def test_scan_returns_200(mock_scores, mock_centroid, mock_get_pool):
    from main import app
    mock_get_pool.return_value = MagicMock()
    mock_centroid.return_value = FAKE_CENTROID
    mock_scores.return_value = FAKE_RAW

    # Bypass lifespan for test
    app.router.lifespan_context = None
    client = TestClient(app, raise_server_exceptions=True)
    resp = client.get("/api/scan?postal=V6B1A1&persona=solo")
    assert resp.status_code == 200
    data = resp.json()
    assert data["fsa"] == "V6B"
    assert data["city"] == "Vancouver"
    assert data["persona"] == "solo"
    assert 0 <= data["overall_score"] <= 100
    assert len(data["categories"]) == 10
    assert set(data["persona_scores"].keys()) == {"solo", "family", "couple", "retiree"}


@patch("routers.scan.get_pool")
@patch("routers.scan.get_postal_centroid", new_callable=AsyncMock)
def test_scan_returns_404_for_unknown_postal(mock_centroid, mock_get_pool):
    from main import app
    mock_get_pool.return_value = MagicMock()
    mock_centroid.return_value = None

    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/scan?postal=Z9Z9Z9&persona=solo")
    assert resp.status_code == 404


def test_scan_returns_400_for_invalid_persona():
    from main import app
    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/scan?postal=V6B1A1&persona=alien")
    assert resp.status_code == 400
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd api && python -m pytest ../tests/test_scan.py -v
```

Expected: tests fail because endpoint returns 503.

- [ ] **Step 3: Rewrite `api/routers/scan.py`**

Replace the entire file content:

```python
"""
GET /api/scan?postal=V6B1A1&persona=solo
Returns full scorecard JSON.
"""
from __future__ import annotations

import time
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

from db.connection import get_pool
from db.queries import get_postal_centroid, get_all_category_scores
from scoring.engine import compute_overall, score_colour, raw_score, invert_crime_score, generate_verdict
from scoring.weights import WEIGHTS, EXPECTED

router = APIRouter()

PERSONAS = list(WEIGHTS.keys())

CATEGORY_META = [
    {"id": "transit",     "name": "Transit & Mobility",              "icon": "transit.png"},
    {"id": "groceries",   "name": "Groceries & Errands",             "icon": "grocery.png"},
    {"id": "dining",      "name": "Dining & Cafes",                  "icon": "dining.png"},
    {"id": "nightlife",   "name": "Nightlife & Entertainment",       "icon": "nightlife.png"},
    {"id": "schools",     "name": "Schools",                         "icon": "transit.png"},
    {"id": "childcare",   "name": "Childcare",                       "icon": "family.png"},
    {"id": "health",      "name": "Health & Medical",                "icon": "hospital.png"},
    {"id": "recreation",  "name": "Recreation, Fitness & Libraries", "icon": "recreation.png"},
    {"id": "parks",       "name": "Parks & Green Space",             "icon": "park.png"},
    {"id": "safety",      "name": "Safety",                          "icon": "safety.png"},
]

# FSA-level in-memory cache. Key: "{fsa}:{persona}". Max ~780 entries (195 FSAs × 4 personas).
_cache: dict[str, tuple[dict, float]] = {}
CACHE_TTL = 86_400  # 24 hours — matches ETL cadence


def _cache_get(key: str) -> dict | None:
    entry = _cache.get(key)
    if entry and time.time() - entry[1] < CACHE_TTL:
        return entry[0]
    return None


def _cache_set(key: str, value: dict) -> None:
    _cache[key] = (value, time.time())


class CategoryResult(BaseModel):
    id: str
    name: str
    icon: str
    score: int
    colour: str
    annotation: str


class ScanResponse(BaseModel):
    postal: str
    fsa: str
    neighbourhood: str
    city: str
    lat: float
    lng: float
    persona: str
    overall_score: int
    verdict: str
    categories: list[CategoryResult]
    persona_scores: dict[str, int]


@router.get("/scan", response_model=ScanResponse)
async def scan_neighbourhood(
    postal: str = Query(..., description="BC postal code, e.g. V6B1A1"),
    persona: str = Query("solo", description="family | solo | couple | retiree"),
):
    if persona not in PERSONAS:
        raise HTTPException(400, f"Invalid persona. Choose from: {', '.join(PERSONAS)}")

    postal_clean = postal.upper().replace(" ", "")
    fsa = postal_clean[:3]
    cache_key = f"{fsa}:{persona}"

    cached = _cache_get(cache_key)
    if cached:
        return cached

    pool = await get_pool()
    async with pool.acquire() as conn:
        centroid = await get_postal_centroid(conn, postal_clean)
        if not centroid:
            raise HTTPException(404, f"Postal code {postal_clean!r} not found.")
        raw_counts = await get_all_category_scores(conn, centroid["lat"], centroid["lng"], fsa)

    # Convert raw counts to 0–100 category scores
    category_scores: dict[str, int] = {}
    for cat in ["transit", "groceries", "dining", "nightlife", "schools",
                "childcare", "health", "recreation", "parks"]:
        category_scores[cat] = raw_score(raw_counts[cat], EXPECTED[cat])
    category_scores["safety"] = invert_crime_score(raw_counts["safety"])

    # Persona-weighted overall scores
    persona_scores = {p: compute_overall(category_scores, p) for p in PERSONAS}
    overall = persona_scores[persona]

    # Best/worst among categories that have non-zero weight for this persona
    weights = WEIGHTS[persona]
    active = {cat: category_scores[cat] for cat in category_scores if weights.get(cat, 0) > 0}
    best = max(active, key=active.get)
    worst = min(active, key=active.get)

    # Build category list
    categories = []
    for meta in CATEGORY_META:
        cat_id = meta["id"]
        score = category_scores[cat_id]
        if cat_id == "safety":
            annotation = f"Safety score: {score}/100"
        else:
            annotation = f"{int(raw_counts[cat_id])} nearby"
        categories.append(CategoryResult(
            id=cat_id,
            name=meta["name"],
            icon=meta["icon"],
            score=score,
            colour=score_colour(score),
            annotation=annotation,
        ))

    city_name = centroid.get("city") or ""
    response = ScanResponse(
        postal=postal_clean,
        fsa=fsa,
        neighbourhood=f"{city_name} · {fsa}" if city_name else fsa,
        city=city_name,
        lat=centroid["lat"],
        lng=centroid["lng"],
        persona=persona,
        overall_score=overall,
        verdict=generate_verdict(overall, persona, best, worst),
        categories=categories,
        persona_scores=persona_scores,
    )

    _cache_set(cache_key, response)
    return response
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd api && python -m pytest ../tests/test_scan.py -v
```

Expected: all 3 tests `PASSED`

- [ ] **Step 5: Commit**

```bash
git add api/routers/scan.py tests/test_scan.py
git commit -m "feat: wire /api/scan to database with FSA-level cache"
```

---

## Task 7: Wire `/api/picks`

**Files:**
- Modify: `api/routers/picks.py`
- Create: `tests/test_picks.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_picks.py`:

```python
"""Tests for GET /api/picks."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient


FAKE_FSA_ROWS = [
    {
        "fsa": "V6B", "city": "Vancouver", "lat": 49.28, "lng": -123.12,
        "transit_score": 90, "groceries_score": 75, "dining_score": 85,
        "nightlife_score": 80, "schools_score": 55, "childcare_score": 50,
        "health_score": 70, "recreation_score": 68, "parks_score": 60,
        "safety_score": 72, "solo_score": 84, "family_score": 65,
        "couple_score": 82, "retiree_score": 70, "overall_score": 75,
        "computed_at": None,
    },
]


@patch("routers.picks.get_pool")
@patch("routers.picks.get_fsa_scores_by_city", new_callable=AsyncMock)
def test_picks_returns_200(mock_scores, mock_get_pool):
    from main import app
    mock_get_pool.return_value = MagicMock()
    mock_scores.return_value = FAKE_FSA_ROWS

    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/picks?city=vancouver&persona=solo")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["rank"] == 1
    assert data[0]["postal_prefix"] == "V6B"
    assert data[0]["neighbourhood"] == "Vancouver · V6B"
    assert isinstance(data[0]["tags"], list)
    assert data[0]["persona_score"] == 84
    assert data[0]["overall_score"] == 75


def test_picks_returns_400_for_invalid_persona():
    from main import app
    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/picks?city=vancouver&persona=alien")
    assert resp.status_code == 400


def test_picks_returns_400_for_unknown_city():
    from main import app
    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/picks?city=atlantis&persona=solo")
    assert resp.status_code == 400


@patch("routers.picks.get_pool")
@patch("routers.picks.get_fsa_scores_by_city", new_callable=AsyncMock)
def test_picks_returns_empty_list_when_no_fsa_data(mock_scores, mock_get_pool):
    from main import app
    mock_get_pool.return_value = MagicMock()
    mock_scores.return_value = []

    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/picks?city=abbotsford&persona=retiree")
    assert resp.status_code == 200
    assert resp.json() == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd api && python -m pytest ../tests/test_picks.py -v
```

Expected: tests fail because endpoint returns 503.

- [ ] **Step 3: Rewrite `api/routers/picks.py`**

Replace the entire file content:

```python
"""
GET /api/picks?city=vancouver&persona=family
Returns top 5 neighbourhood list ranked by persona score.
"""
from __future__ import annotations

from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

from db.connection import get_pool
from db.queries import get_fsa_scores_by_city
from scoring.weights import WEIGHTS

router = APIRouter()

PERSONAS = list(WEIGHTS.keys())

CITIES: dict[str, str] = {
    "vancouver":       "Vancouver",
    "richmond":        "Richmond",
    "burnaby":         "Burnaby",
    "surrey":          "Surrey",
    "north-vancouver": "North Vancouver",
    "coquitlam":       "Coquitlam",
    "new-westminster": "New Westminster",
    "langley":         "Langley",
    "delta":           "Delta",
    "abbotsford":      "Abbotsford",
}

TAG_LABELS: dict[str, str] = {
    "transit":    "Great transit",
    "groceries":  "Walkable errands",
    "dining":     "Dining scene",
    "nightlife":  "Nightlife",
    "schools":    "Good schools",
    "childcare":  "Family-friendly",
    "health":     "Health access",
    "recreation": "Active lifestyle",
    "parks":      "Green space",
    "safety":     "Safe area",
}


def _derive_tags(row: dict, threshold: int = 65) -> list[str]:
    """Return up to 3 labels for categories scoring at or above threshold."""
    scored = {
        cat: row[f"{cat}_score"]
        for cat in TAG_LABELS
    }
    return [
        TAG_LABELS[cat]
        for cat, score in sorted(scored.items(), key=lambda x: x[1], reverse=True)
        if score >= threshold
    ][:3]


class PickItem(BaseModel):
    rank: int
    neighbourhood: str
    postal_prefix: str
    tags: list[str]
    persona_score: int
    overall_score: int


@router.get("/picks", response_model=list[PickItem])
async def get_picks(
    city: str = Query("vancouver", description="City slug e.g. vancouver, burnaby"),
    persona: str = Query("family", description="family | solo | couple | retiree"),
):
    if persona not in PERSONAS:
        raise HTTPException(400, f"Invalid persona. Choose from: {', '.join(PERSONAS)}")

    city_slug = city.lower().replace(" ", "-")
    city_name = CITIES.get(city_slug)
    if not city_name:
        raise HTTPException(400, f"Unknown city. Choose from: {', '.join(CITIES)}")

    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await get_fsa_scores_by_city(conn, city_name, persona, limit=5)

    return [
        PickItem(
            rank=i + 1,
            neighbourhood=f"{city_name} · {row['fsa']}",
            postal_prefix=row["fsa"],
            tags=_derive_tags(row),
            persona_score=row[f"{persona}_score"],
            overall_score=row["overall_score"],
        )
        for i, row in enumerate(rows)
    ]
```

- [ ] **Step 4: Run all tests to verify everything passes**

```bash
cd api && python -m pytest ../tests/ -v
```

Expected: all tests `PASSED`

- [ ] **Step 5: Commit**

```bash
git add api/routers/picks.py tests/test_picks.py
git commit -m "feat: wire /api/picks to fsa_scores table"
```

---

## Verification

After all tasks complete, do a final smoke-check:

- [ ] **Run the full test suite**

```bash
cd api && python -m pytest ../tests/ -v --tb=short
```

Expected: all tests green, no warnings about unresolved imports.

- [ ] **Confirm ETL run order is documented**

The correct order is now:
1. `python tools/fetch_osm_pois.py`
2. `python tools/fetch_gtfs_transit.py`
3. `python tools/fetch_statscan_crime.py`
4. `python tools/load_postal_centroids.py`
5. `python tools/load_to_postgres.py`
6. `python tools/score_fsa.py`

- [ ] **Final commit if any loose files**

```bash
git status
# Stage and commit anything unstaged
```
