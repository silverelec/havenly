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
    """Cache miss + 6-digit Nominatim error + FSA Nominatim error → StatCan centroid, NOT cached."""
    from geocoding import resolve_postal

    conn = AsyncMock()
    # Call 1: geocache miss. Call 2: exact postal_code lookup (no match). Call 3: FSA fallback.
    conn.fetchrow = AsyncMock(side_effect=[
        None,                                               # geocache miss
        None,                                               # exact postal_code lookup (no match)
        {"lat": 49.24, "lng": -122.99, "city": "Burnaby"}, # FSA fallback
    ])
    conn.execute = AsyncMock()

    with patch("geocoding.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        # Both the 6-digit and FSA-level Nominatim calls raise an exception
        mock_client.get = AsyncMock(side_effect=Exception("connection timeout"))
        mock_client_cls.return_value = mock_client

        result = run(resolve_postal(conn, "V5C0L5"))

    assert result == {"lat": 49.24, "lng": -122.99, "city": "Burnaby"}
    # StatCan fallback must NOT be written to geocache
    conn.execute.assert_not_called()


def test_resolve_postal_uses_nominatim_fsa_on_6digit_failure():
    """Cache miss + 6-digit Nominatim returns empty + FSA Nominatim succeeds → cached as 'nominatim_fsa'."""
    from geocoding import resolve_postal

    conn = AsyncMock()
    # Call 1: geocache miss. Call 2: city lookup from postal_centroids.
    conn.fetchrow = AsyncMock(side_effect=[
        None,
        {"city": "Burnaby"},
    ])
    conn.execute = AsyncMock()

    mock_empty_resp = MagicMock()
    mock_empty_resp.raise_for_status = MagicMock()
    mock_empty_resp.json.return_value = []  # 6-digit returns no results

    mock_fsa_resp = MagicMock()
    mock_fsa_resp.raise_for_status = MagicMock()
    mock_fsa_resp.json.return_value = [{"lat": "49.2500", "lon": "-122.9900"}]

    with patch("geocoding.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        # First call (6-digit) → empty; second call (FSA) → result
        mock_client.get = AsyncMock(side_effect=[mock_empty_resp, mock_fsa_resp])
        mock_client_cls.return_value = mock_client

        result = run(resolve_postal(conn, "V5C0L5"))

    assert result["lat"] == pytest.approx(49.2500)
    assert result["lng"] == pytest.approx(-122.9900)
    assert result["city"] == "Burnaby"
    conn.execute.assert_called_once()
    assert conn.execute.call_args[0][5] == "nominatim_fsa"


def test_resolve_postal_raises_404_when_all_sources_fail():
    """Cache miss + Nominatim error + no FSA centroid → HTTPException 404."""
    from geocoding import resolve_postal

    conn = AsyncMock()
    # Call 1: geocache miss. Call 2: exact postal_code lookup (miss). Call 3: FSA row missing.
    conn.fetchrow = AsyncMock(side_effect=[None, None, None])

    with patch("geocoding.httpx.AsyncClient") as mock_client_cls:
        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(side_effect=Exception("connection timeout"))
        mock_client_cls.return_value = mock_client

        with pytest.raises(HTTPException) as exc_info:
            run(resolve_postal(conn, "V9Z9Z9"))

    assert exc_info.value.status_code == 404
