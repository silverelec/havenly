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
    "parks": 2, "safety": (400.0, 2500.0),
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


@pytest.mark.parametrize("postal", ["V6B", "V6B1A", "V6B1A1X", "VVVVVV", "V" + "9" * 500])
@patch("routers.scan.get_pool", new_callable=AsyncMock)
def test_scan_rejects_malformed_postal_before_db(mock_get_pool, postal):
    from main import app
    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/scan", params={"postal": postal})
    assert resp.status_code in (400, 422)
    mock_get_pool.assert_not_called()


def test_scan_accepts_spaces_hyphens_and_lowercase():
    from routers.scan import clean_postal
    assert clean_postal("v6b 1a1") == clean_postal("V6B-1A1") == "V6B1A1"


def test_scan_cache_is_bounded():
    from routers import scan
    with patch.object(scan, "CACHE_MAX", 3), patch.dict(scan._cache, clear=True):
        for i in range(10):
            scan._cache_set(f"key{i}", MagicMock())
        assert list(scan._cache) == ["key7", "key8", "key9"]
