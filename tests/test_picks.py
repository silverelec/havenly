"""Tests for GET /api/picks."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from fastapi.testclient import TestClient


FAKE_FSA_ROWS = [
    {
        "postal_code": "V6B1A1", "fsa": "V6B", "city": "Vancouver", "lat": 49.28, "lng": -123.12,
        "transit_score": 90, "groceries_score": 75, "dining_score": 85,
        "nightlife_score": 80, "schools_score": 55, "childcare_score": 50,
        "health_score": 70, "recreation_score": 68, "parks_score": 60,
        "safety_score": 72, "solo_score": 84, "family_score": 65,
        "couple_score": 82, "retiree_score": 70, "overall_score": 75,
        "computed_at": None,
    },
]


@patch("routers.picks.get_pool", new_callable=AsyncMock)
@patch("routers.picks.get_fsa_scores_by_city", new_callable=AsyncMock)
def test_picks_returns_200(mock_scores, mock_get_pool):
    from main import app
    mock_pool = MagicMock()
    mock_conn_ctx = AsyncMock()
    mock_conn_ctx.__aenter__ = AsyncMock(return_value=AsyncMock())
    mock_conn_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire = MagicMock(return_value=mock_conn_ctx)
    mock_get_pool.return_value = mock_pool
    mock_scores.return_value = FAKE_FSA_ROWS

    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/picks?city=vancouver&persona=solo")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    assert data[0]["rank"] == 1
    assert data[0]["postal_prefix"] == "V6B1A1"
    assert data[0]["neighbourhood"] == "Vancouver · V6B1A1"
    assert data[0]["tags"] == ["Great transit", "Dining scene", "Nightlife"]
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


@patch("routers.picks.get_pool", new_callable=AsyncMock)
@patch("routers.picks.get_fsa_scores_by_city", new_callable=AsyncMock)
def test_picks_returns_empty_list_when_no_fsa_data(mock_scores, mock_get_pool):
    from main import app
    mock_pool = MagicMock()
    mock_conn_ctx = AsyncMock()
    mock_conn_ctx.__aenter__ = AsyncMock(return_value=AsyncMock())
    mock_conn_ctx.__aexit__ = AsyncMock(return_value=False)
    mock_pool.acquire = MagicMock(return_value=mock_conn_ctx)
    mock_get_pool.return_value = mock_pool
    mock_scores.return_value = []

    app.router.lifespan_context = None
    client = TestClient(app)
    resp = client.get("/api/picks?city=abbotsford&persona=retiree")
    assert resp.status_code == 200
    assert resp.json() == []
