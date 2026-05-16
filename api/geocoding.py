"""
Postal code resolution chain for /api/scan.

resolve_postal(conn, postal_clean) -> {"lat": float, "lng": float, "city": str}

Chain:
  1. postal_geocache table (DB hit → return immediately)
  2. Nominatim 6-digit exact (cached as 'nominatim' on hit)
  3. Nominatim FSA-level (cached as 'nominatim_fsa' on hit)
  4. StatCan FSA centroid — not cached, retried every request
  5. HTTPException(404) if all four fail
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
    Raises HTTPException(404) only if DB geocache, Nominatim (6-digit), Nominatim (FSA),
    and StatCan FSA centroid all fail.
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

    # 2. Nominatim 6-digit exact
    nom_lat, nom_lng = await _call_nominatim(postal_clean)
    if nom_lat is not None:
        await _write_geocache(conn, postal_clean, nom_lat, nom_lng, fsa, "nominatim")
        city = await _get_city(conn, fsa)
        return {"lat": nom_lat, "lng": nom_lng, "city": city}

    # 3. Nominatim FSA-level (building-weighted centroid, cached per 6-digit code)
    fsa_nom_lat, fsa_nom_lng = await _call_nominatim(fsa)
    if fsa_nom_lat is not None:
        await _write_geocache(conn, postal_clean, fsa_nom_lat, fsa_nom_lng, fsa, "nominatim_fsa")
        city = await _get_city(conn, fsa)
        return {"lat": fsa_nom_lat, "lng": fsa_nom_lng, "city": city}

    # 4. CSV-sourced postal centroid — exact match first, then any postal in the FSA.
    #    Deliberately not cached so future Nominatim coverage improvements are picked up.
    fsa_row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE postal_code = $1",
        postal_clean,
    )
    if not fsa_row:
        fsa_row = await conn.fetchrow(
            "SELECT lat, lng, city FROM postal_centroids WHERE fsa = $1 LIMIT 1",
            fsa,
        )
    if not fsa_row:
        raise HTTPException(404, f"Postal code {postal_clean!r} not found.")

    return {"lat": fsa_row["lat"], "lng": fsa_row["lng"], "city": fsa_row["city"] or ""}


async def _call_nominatim(postal: str) -> tuple[float | None, float | None]:
    """Call Nominatim with any postal string (6-digit or FSA). Returns (lat, lng) or (None, None)."""
    try:
        async with httpx.AsyncClient(headers=NOMINATIM_HEADERS, timeout=NOMINATIM_TIMEOUT) as client:
            resp = await client.get(NOMINATIM_URL, params={
                "postalcode": postal,
                "country": "CA",
                "format": "json",
                "limit": 1,
            })
            resp.raise_for_status()
            results = resp.json()
            if results:
                return float(results[0]["lat"]), float(results[0]["lon"])
    except Exception as exc:
        log.warning("Nominatim lookup failed for %s: %s", postal, exc)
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
