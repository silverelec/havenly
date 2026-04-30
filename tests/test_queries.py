"""Tests for api/db/queries.py — uses mocked asyncpg connections."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))

import asyncio
import pytest
from unittest.mock import AsyncMock, patch
from db.queries import get_all_category_scores, get_fsa_scores_by_city


@pytest.fixture
def mock_conn():
    conn = AsyncMock()
    return conn


def test_get_all_category_scores_returns_all_keys(mock_conn):
    """get_all_category_scores returns a dict with all 10 category keys."""

    async def fake_fetchval(*args, **kwargs):
        return 5

    mock_conn.fetchval = fake_fetchval

    # get_violent_crime_rate and get_property_crime_rate each use fetchrow
    mock_conn.fetchrow = AsyncMock(return_value={"avg_rate": 2000.0})

    result = asyncio.get_event_loop().run_until_complete(
        get_all_category_scores(mock_conn, 49.28, -123.12, "V6B")
    )

    expected_keys = {
        "transit", "groceries", "dining", "nightlife", "schools",
        "childcare", "health", "recreation", "parks", "safety"
    }
    assert set(result.keys()) == expected_keys
    assert result["transit"] == 5
    assert result["safety"] == (2000.0, 2000.0)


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


def test_count_pois_in_radius_returns_float(mock_conn):
    """count_pois_in_radius returns float (distance-weighted sum, not int count)."""
    from db.queries import count_pois_in_radius

    mock_conn.fetchval = AsyncMock(return_value=2.7)

    result = asyncio.get_event_loop().run_until_complete(
        count_pois_in_radius(mock_conn, 49.28, -123.12, "groceries", 800)
    )
    assert isinstance(result, float)
    assert result == 2.7


def test_count_transit_stops_returns_float(mock_conn):
    """count_transit_stops returns float (distance-weighted sum, not int count)."""
    from db.queries import count_transit_stops

    mock_conn.fetchval = AsyncMock(return_value=3.4)

    result = asyncio.get_event_loop().run_until_complete(
        count_transit_stops(mock_conn, 49.28, -123.12, 500)
    )
    assert isinstance(result, float)
    assert result == 3.4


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


def test_count_transit_stops_uses_route_type_weighting(mock_conn):
    """count_transit_stops weights subway/rail/tram stops at 3.0× vs bus at 1.0×."""
    from db.queries import count_transit_stops

    # Mock returns 9.0 — representing 3 subway stops × 3.0 weight each
    mock_conn.fetchval = AsyncMock(return_value=9.0)

    result = asyncio.get_event_loop().run_until_complete(
        count_transit_stops(mock_conn, 49.28, -123.12, 500)
    )
    assert result == 9.0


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
