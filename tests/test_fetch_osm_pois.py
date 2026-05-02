"""Tests for tools/fetch_osm_pois.py — coordinate extraction for nodes and ways."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from unittest.mock import MagicMock, patch


def _make_mock_response(elements):
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {"elements": elements}
    return mock_resp


def test_fetch_chunk_extracts_node_coordinates():
    """Node elements with top-level lat/lon are extracted correctly."""
    from fetch_osm_pois import _fetch_chunk

    elements = [
        {"type": "node", "lat": 49.248, "lon": -122.997, "tags": {"amenity": "school"}},
    ]
    with patch("fetch_osm_pois.requests.post", return_value=_make_mock_response(elements)):
        result = _fetch_chunk(1, {"name": "Test", "bbox": (49.0, -123.5, 49.5, -122.5)})

    assert len(result) == 1
    assert result[0]["lat"] == 49.248
    assert result[0]["lng"] == -122.997
    assert result[0]["category"] == "schools"


def test_fetch_chunk_extracts_way_center_coordinates():
    """Way/relation elements with center sub-object are extracted correctly."""
    from fetch_osm_pois import _fetch_chunk

    elements = [
        {
            "type": "way",
            "center": {"lat": 49.260, "lon": -123.010},
            "tags": {"leisure": "park"},
        },
    ]
    with patch("fetch_osm_pois.requests.post", return_value=_make_mock_response(elements)):
        result = _fetch_chunk(1, {"name": "Test", "bbox": (49.0, -123.5, 49.5, -122.5)})

    assert len(result) == 1
    assert result[0]["lat"] == 49.260
    assert result[0]["lng"] == -123.010
    assert result[0]["category"] == "parks"


def test_fetch_chunk_skips_elements_without_coordinates():
    """Elements lacking both top-level and center coordinates are silently dropped."""
    from fetch_osm_pois import _fetch_chunk

    elements = [
        {"type": "way", "tags": {"amenity": "school"}},
    ]
    with patch("fetch_osm_pois.requests.post", return_value=_make_mock_response(elements)):
        result = _fetch_chunk(1, {"name": "Test", "bbox": (49.0, -123.5, 49.5, -122.5)})

    assert result == []
