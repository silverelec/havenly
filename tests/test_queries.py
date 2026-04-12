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
