# Postal Code Geocoding Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve 6-character BC postal codes to precise lat/lng via Nominatim, with DB-persisted caching and silent FSA fallback.

**Architecture:** A new `postal_geocache` table stores every resolved postal code permanently so Nominatim is called at most once per code in the app's lifetime. A new `api/geocoding.py` module owns the resolution chain (DB cache → Nominatim → FSA centroid fallback). `api/routers/scan.py` gains V-prefix validation and swaps its centroid call for `resolve_postal`.

**Tech Stack:** FastAPI, asyncpg, httpx (async HTTP), PostgreSQL, Nominatim public API

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `api/requirements.txt` | Modify | Add `httpx` |
| `schema.sql` | Modify | Add `postal_geocache` table DDL |
| `api/geocoding.py` | Create | Resolution chain: DB cache → Nominatim → FSA fallback |
| `api/routers/scan.py` | Modify | V-prefix validation, swap centroid call, update cache key |
| `tests/test_geocoding.py` | Create | Unit tests for `resolve_postal` (4 cases) |
| `tests/test_scan.py` | Modify | Update mocks + add non-BC 400 test |

---

## Task 1: Add httpx dependency

**Files:**
- Modify: `api/requirements.txt`

- [ ] **Step 1: Add httpx to requirements.txt**

Replace the file contents with:

```
fastapi>=0.115.0
uvicorn[standard]>=0.30.0
asyncpg>=0.29.0
pydantic>=2.0.0
python-dotenv>=1.0.0
httpx>=0.27.0
```

- [ ] **Step 2: Install**

```bash
cd api && .venv/Scripts/pip install httpx>=0.27.0
```

Expected: `Successfully installed httpx-...`

- [ ] **Step 3: Verify existing tests now collect**

```bash
cd .. && api/.venv/Scripts/python -m pytest tests/ --collect-only -q
```

Expected: All test files collected, no `ModuleNotFoundError: No module named 'httpx'`.

- [ ] **Step 4: Commit**

```bash
git add api/requirements.txt
git commit -m "chore: add httpx dependency"
```

---

## Task 2: Add postal_geocache table to schema

**Files:**
- Modify: `schema.sql`

- [ ] **Step 1: Append table DDL to schema.sql**

Add after the `fsa_scores` block at the end of the file:

```sql
-- ── postal_geocache ───────────────────────────────────────────────────────────
-- Persisted geocoding results for 6-char BC postal codes.
-- source: 'nominatim' = precise coordinate from Nominatim API
--         'fsa_fallback' = FSA centroid used when Nominatim was unavailable
-- No TTL: postal code coordinates are stable. Populated on-demand by /api/scan.
CREATE TABLE IF NOT EXISTS postal_geocache (
    postal_code  VARCHAR(6)        NOT NULL PRIMARY KEY,
    lat          DOUBLE PRECISION  NOT NULL,
    lng          DOUBLE PRECISION  NOT NULL,
    fsa          CHAR(3)           NOT NULL,
    source       VARCHAR(20)       NOT NULL,
    created_at   TIMESTAMPTZ       DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_geocache_fsa ON postal_geocache(fsa);
```

- [ ] **Step 2: Apply migration to the running database**

```bash
psql $DATABASE_URL -c "
CREATE TABLE IF NOT EXISTS postal_geocache (
    postal_code  VARCHAR(6)        NOT NULL PRIMARY KEY,
    lat          DOUBLE PRECISION  NOT NULL,
    lng          DOUBLE PRECISION  NOT NULL,
    fsa          CHAR(3)           NOT NULL,
    source       VARCHAR(20)       NOT NULL,
    created_at   TIMESTAMPTZ       DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_geocache_fsa ON postal_geocache(fsa);
"
```

Expected: `CREATE TABLE` and `CREATE INDEX`

- [ ] **Step 3: Commit**

```bash
git add schema.sql
git commit -m "feat: add postal_geocache table"
```

---

## Task 3: Write failing tests for api/geocoding.py

**Files:**
- Create: `tests/test_geocoding.py`

- [ ] **Step 1: Create the test file**

```python
"""Tests for api/geocoding.py — four resolution chain cases."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def test_resolve_postal_returns_geocache_hit():
    """When postal_geocache has a row, return it immediately without calling Nominatim."""
    from geocoding import resolve_postal

    conn = AsyncMock()
    # Call 1: geocache hit. Call 2: city lookup from postal_centroids.
    conn.fetchrow = AsyncMock(side_effect=[
        {"lat": 49.248, "lng": -122.997},
        {"city": "Burnaby"},
    ])

    result = run(resolve_postal(conn, "V5C0L5"))

    assert result == {"lat": 49.248, "lng": -122.997, "city": "Burnaby"}
    # execute (geocache write) must NOT have been called
    conn.execute.assert_not_called()


def test_resolve_postal_calls_nominatim_on_cache_miss():
    """Cache miss → Nominatim success → stores result → returns precise coords."""
    from geocoding import resolve_postal

    conn = AsyncMock()
    # Call 1: geocache miss. Call 2: city lookup from postal_centroids.
    conn.fetchrow = AsyncMock(side_effect=[
        None,
        {"city": "Burnaby"},
    ])
    conn.execute = AsyncMock()

    mock_response = MagicMock()
    mock_response.raise_for_status = MagicMock()
    mock_response.json.return_value = [{"lat": "49.2488", "lon": "-122.9980"}]

    with patch("geocoding.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client_cls.return_value = mock_client

        result = run(resolve_postal(conn, "V5C0L5"))

    assert result["lat"] == pytest.approx(49.2488)
    assert result["lng"] == pytest.approx(-122.9980)
    assert result["city"] == "Burnaby"
    # geocache write must have been called with source='nominatim'
    conn.execute.assert_called_once()
    assert conn.execute.call_args[0][5] == "nominatim"


def test_resolve_postal_falls_back_to_fsa_on_nominatim_failure():
    """Cache miss + Nominatim error → FSA centroid fallback stored as 'fsa_fallback'."""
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
        mock_client.get = AsyncMock(side_effect=Exception("connection timeout"))
        mock_client_cls.return_value = mock_client

        result = run(resolve_postal(conn, "V5C0L5"))

    assert result == {"lat": 49.24, "lng": -122.99, "city": "Burnaby"}
    conn.execute.assert_called_once()
    assert conn.execute.call_args[0][5] == "fsa_fallback"


def test_resolve_postal_raises_404_when_all_sources_fail():
    """Cache miss + Nominatim error + no FSA centroid → HTTPException 404."""
    from geocoding import resolve_postal

    conn = AsyncMock()
    # Call 1: geocache miss. Call 2: FSA row missing.
    conn.fetchrow = AsyncMock(side_effect=[None, None])

    with patch("geocoding.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(side_effect=Exception("connection timeout"))
        mock_client_cls.return_value = mock_client

        with pytest.raises(HTTPException) as exc_info:
            run(resolve_postal(conn, "V9Z9Z9"))

    assert exc_info.value.status_code == 404
```

- [ ] **Step 2: Run tests to confirm they all fail**

```bash
api/.venv/Scripts/python -m pytest tests/test_geocoding.py -v
```

Expected: 4 errors — `ModuleNotFoundError: No module named 'geocoding'`

---

## Task 4: Implement api/geocoding.py

**Files:**
- Create: `api/geocoding.py`

- [ ] **Step 1: Create the module**

```python
"""
Postal code resolution chain for /api/scan.

resolve_postal(conn, postal_clean) -> {"lat": float, "lng": float, "city": str}

Chain:
  1. postal_geocache table (DB hit → return immediately)
  2. Nominatim public geocoding API
  3. FSA centroid from postal_centroids (silent fallback)
  4. HTTPException(404) if all three fail
"""
from __future__ import annotations

import logging

import httpx
from fastapi import HTTPException
import asyncpg

log = logging.getLogger(__name__)

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_HEADERS = {"User-Agent": "RealEstateNeighbourhoodScan/1.0"}
NOMINATIM_TIMEOUT = 3.0


async def resolve_postal(conn: asyncpg.Connection, postal_clean: str) -> dict:
    """
    Resolve a cleaned 6-char postal code to {lat, lng, city}.
    Raises HTTPException(404) only if DB geocache, Nominatim, and FSA centroid all fail.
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

    # 2. Nominatim
    nom_lat, nom_lng = await _call_nominatim(postal_clean)

    if nom_lat is not None:
        await _write_geocache(conn, postal_clean, nom_lat, nom_lng, fsa, "nominatim")
        city = await _get_city(conn, fsa)
        return {"lat": nom_lat, "lng": nom_lng, "city": city}

    # 3. FSA centroid fallback
    fsa_row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE fsa = $1 LIMIT 1",
        fsa,
    )
    if not fsa_row:
        raise HTTPException(404, f"Postal code {postal_clean!r} not found.")

    await _write_geocache(conn, postal_clean, fsa_row["lat"], fsa_row["lng"], fsa, "fsa_fallback")
    return {"lat": fsa_row["lat"], "lng": fsa_row["lng"], "city": fsa_row["city"] or ""}


async def _call_nominatim(postal_clean: str) -> tuple[float | None, float | None]:
    """Call Nominatim. Returns (lat, lng) on success, (None, None) on any failure."""
    try:
        async with httpx.AsyncClient(headers=NOMINATIM_HEADERS, timeout=NOMINATIM_TIMEOUT) as client:
            resp = await client.get(NOMINATIM_URL, params={
                "postalcode": postal_clean,
                "country": "CA",
                "format": "json",
                "limit": 1,
            })
            resp.raise_for_status()
            results = resp.json()
            if results:
                return float(results[0]["lat"]), float(results[0]["lon"])
    except Exception as exc:
        log.warning("Nominatim lookup failed for %s: %s", postal_clean, exc)
    return None, None


async def _write_geocache(
    conn: asyncpg.Connection,
    postal_clean: str,
    lat: float,
    lng: float,
    fsa: str,
    source: str,
) -> None:
    """Write to postal_geocache. Swallows errors so a DB failure never breaks the response."""
    try:
        await conn.execute(
            """INSERT INTO postal_geocache (postal_code, lat, lng, fsa, source)
               VALUES ($1, $2, $3, $4, $5)
               ON CONFLICT (postal_code) DO NOTHING""",
            postal_clean, lat, lng, fsa, source,
        )
    except Exception as exc:
        log.warning("postal_geocache write failed for %s: %s", postal_clean, exc)


async def _get_city(conn: asyncpg.Connection, fsa: str) -> str:
    """Fetch city label from postal_centroids by FSA. Returns empty string if not mapped."""
    row = await conn.fetchrow(
        "SELECT city FROM postal_centroids WHERE fsa = $1 LIMIT 1",
        fsa,
    )
    return (row["city"] or "") if row else ""
```

- [ ] **Step 2: Run tests to confirm they all pass**

```bash
api/.venv/Scripts/python -m pytest tests/test_geocoding.py -v
```

Expected:
```
PASSED tests/test_geocoding.py::test_resolve_postal_returns_geocache_hit
PASSED tests/test_geocoding.py::test_resolve_postal_calls_nominatim_on_cache_miss
PASSED tests/test_geocoding.py::test_resolve_postal_falls_back_to_fsa_on_nominatim_failure
PASSED tests/test_geocoding.py::test_resolve_postal_raises_404_when_all_sources_fail
4 passed
```

- [ ] **Step 3: Commit**

```bash
git add api/geocoding.py tests/test_geocoding.py
git commit -m "feat: add postal geocoding module with Nominatim + FSA fallback"
```

---

## Task 5: Update api/routers/scan.py

**Files:**
- Modify: `api/routers/scan.py`

- [ ] **Step 1: Update imports**

Replace:
```python
from db.queries import get_postal_centroid, get_all_category_scores
```
With:
```python
from db.queries import get_all_category_scores
from geocoding import resolve_postal
```

- [ ] **Step 2: Add V-prefix validation and swap centroid call**

Replace the block:
```python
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
```

With:
```python
    postal_clean = postal.upper().replace(" ", "")
    if not postal_clean.startswith("V"):
        raise HTTPException(400, "Only BC postal codes (starting with V) are supported.")
    fsa = postal_clean[:3]
    cache_key = f"{postal_clean}:{persona}"

    cached = _cache_get(cache_key)
    if cached:
        return cached

    pool = await get_pool()
    async with pool.acquire() as conn:
        centroid = await resolve_postal(conn, postal_clean)
        raw_counts = await get_all_category_scores(conn, centroid["lat"], centroid["lng"], fsa)
```

- [ ] **Step 3: Update cache comment**

Replace:
```python
# FSA-level in-memory cache. Key: "{fsa}:{persona}". Max ~780 entries (195 FSAs × 4 personas).
```
With:
```python
# Postal-level in-memory cache. Key: "{postal_code}:{persona}".
```

---

## Task 6: Update tests/test_scan.py

**Files:**
- Modify: `tests/test_scan.py`

- [ ] **Step 1: Replace the file with the updated version**

```python
"""Tests for GET /api/scan."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi import HTTPException
from fastapi.testclient import TestClient


FAKE_CENTROID = {"lat": 49.28, "lng": -123.12, "city": "Vancouver"}
FAKE_RAW = {
    "transit": 4, "groceries": 3, "dining": 12, "nightlife": 5,
    "schools": 2, "childcare": 1, "health": 4, "recreation": 3,
    "parks": 2, "safety": 3000.0,
}


@patch("routers.scan.get_pool", new_callable=AsyncMock)
@patch("routers.scan.resolve_postal", new_callable=AsyncMock)
@patch("routers.scan.get_all_category_scores", new_callable=AsyncMock)
def test_scan_returns_200(mock_scores, mock_resolve, mock_get_pool):
    from main import app
    mock_pool = MagicMock()
    mock_conn_ctx = AsyncMock()
    mock_conn_ctx.__aenter__ = AsyncMock(return_value=AsyncMock())
    mock_conn_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire = MagicMock(return_value=mock_conn_ctx)
    mock_get_pool.return_value = mock_pool
    mock_resolve.return_value = FAKE_CENTROID
    mock_scores.return_value = FAKE_RAW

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


@patch("routers.scan.get_pool", new_callable=AsyncMock)
@patch("routers.scan.resolve_postal", new_callable=AsyncMock)
def test_scan_returns_404_for_unknown_postal(mock_resolve, mock_get_pool):
    from main import app
    mock_pool = MagicMock()
    mock_conn_ctx = AsyncMock()
    mock_conn_ctx.__aenter__ = AsyncMock(return_value=AsyncMock())
    mock_conn_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire = MagicMock(return_value=mock_conn_ctx)
    mock_get_pool.return_value = mock_pool
    mock_resolve.side_effect = HTTPException(404, "Postal code not found.")

    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/scan?postal=V9Z9Z9&persona=solo")
    assert resp.status_code == 404


def test_scan_returns_400_for_non_bc_postal():
    from main import app
    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/scan?postal=M5V1A1&persona=solo")
    assert resp.status_code == 400
    assert "BC postal codes" in resp.json()["detail"]


def test_scan_returns_400_for_invalid_persona():
    from main import app
    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/scan?postal=V6B1A1&persona=alien")
    assert resp.status_code == 400
```

- [ ] **Step 2: Run the full test suite**

```bash
api/.venv/Scripts/python -m pytest tests/ -v
```

Expected: all tests pass, including the 4 geocoding tests and updated scan tests.

- [ ] **Step 3: Commit**

```bash
git add api/routers/scan.py tests/test_scan.py
git commit -m "feat: wire resolve_postal into /api/scan with V-prefix validation"
```
