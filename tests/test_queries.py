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

    async def fake_fetchval(*args, **kwargs):
        return 5

    mock_conn.fetchval = fake_fetchval

    # get_crime_rate uses fetchrow — return a mapping with avg_rate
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
    assert result["safety"] == 2000.0
