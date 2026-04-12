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


@patch("routers.scan.get_pool", new_callable=AsyncMock)
@patch("routers.scan.get_postal_centroid", new_callable=AsyncMock)
@patch("routers.scan.get_all_category_scores", new_callable=AsyncMock)
def test_scan_returns_200(mock_scores, mock_centroid, mock_get_pool):
    from main import app
    mock_pool = MagicMock()
    mock_conn_ctx = AsyncMock()
    mock_conn_ctx.__aenter__ = AsyncMock(return_value=AsyncMock())
    mock_conn_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire = MagicMock(return_value=mock_conn_ctx)
    mock_get_pool.return_value = mock_pool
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


@patch("routers.scan.get_pool", new_callable=AsyncMock)
@patch("routers.scan.get_postal_centroid", new_callable=AsyncMock)
def test_scan_returns_404_for_unknown_postal(mock_centroid, mock_get_pool):
    from main import app
    mock_pool = MagicMock()
    mock_conn_ctx = AsyncMock()
    mock_conn_ctx.__aenter__ = AsyncMock(return_value=AsyncMock())
    mock_conn_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire = MagicMock(return_value=mock_conn_ctx)
    mock_get_pool.return_value = mock_pool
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
