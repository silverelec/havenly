"""
PostGIS spatial queries against the Havenly database.
Returns raw POI counts per category for a given lat/lng.
"""

from __future__ import annotations
import asyncio
import asyncpg

# Search radii in metres per category
RADII: dict[str, int] = {
    "transit":    500,
    "groceries":  800,
    "dining":     500,
    "nightlife":  500,
    "schools":    1500,
    "childcare":  1000,
    "health":     2000,
    "recreation": 1000,
    "parks":      1000,
}

# Multi-band distance scoring for proximity-sensitive categories
RADII_BANDS: dict[str, list[tuple[int, float]]] = {
    "groceries": [(300, 1.0), (600, 0.6), (800, 0.3)],
    "parks":     [(300, 1.0), (600, 0.6), (1000, 0.3)],
    "childcare": [(500, 1.0), (750, 0.6), (1000, 0.3)],
}

_MULTIBAND_CATS = frozenset(RADII_BANDS)


async def get_postal_centroid(conn: asyncpg.Connection, postal: str) -> dict | None:
    clean = postal.upper().replace(" ", "")
    row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE postal_code = $1",
        clean,
    )
    if row:
        return dict(row)
    # Fall back to any postal code in the same FSA
    row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE fsa = $1 LIMIT 1",
        clean[:3],
    )
    return dict(row) if row else None


async def count_pois_in_radius(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    category: str,
    radius_m: int,
) -> float:
    return await conn.fetchval(
        """
        SELECT COALESCE(SUM(
            1.0 - ST_Distance(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography) / $4
        ), 0)
        FROM poi_points
        WHERE category = $3
        AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)
        """,
        lat, lng, category, float(radius_m),
    )


async def count_transit_stops(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    radius_m: int = 500,
) -> float:
    return await conn.fetchval(
        """
        SELECT COALESCE(SUM(
            CASE WHEN route_type IN (0,1,2) THEN 3.0
                 WHEN route_type = 3        THEN 1.0
                 ELSE 0.5 END
        ), 0)
        FROM transit_stops
        WHERE ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $3)
        """,
        lat, lng, float(radius_m),
    )


async def count_pois_multiband(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    category: str,
) -> float:
    """Weighted POI count across distance bands. Inner band exclusive to avoid double-counting.

    Uses COUNT(*) rather than a distance-weighted SUM because the band weights (1.0/0.6/0.3)
    already encode the distance gradient — adding intra-band decay would double-penalise
    mid-band POIs.
    """
    bands = RADII_BANDS[category]
    total = 0.0
    for i, (radius, weight) in enumerate(bands):
        if i == 0:
            val = await conn.fetchval(
                """
                SELECT COUNT(*) FROM poi_points
                WHERE category = $3
                AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)
                """,
                lat, lng, category, float(radius),
            )
        else:
            inner = float(bands[i - 1][0])
            val = await conn.fetchval(
                """
                SELECT COUNT(*) FROM poi_points
                WHERE category = $3
                AND ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $5)
                AND NOT ST_DWithin(geom, ST_SetSRID(ST_MakePoint($2,$1),4326)::geography, $4)
                """,
                lat, lng, category, inner, float(radius),
            )
        total += weight * float(val)
    return total


async def get_violent_crime_rate(conn: asyncpg.Connection, fsa: str) -> float:
    row = await conn.fetchrow(
        """
        SELECT AVG(rate_per_100k) AS avg_rate
        FROM crime_stats
        WHERE fsa = $1
        AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)
        AND (incident_type ILIKE '%assault%'
             OR incident_type ILIKE '%robbery%'
             OR incident_type ILIKE '%homicide%')
        """,
        fsa.upper(),
    )
    return float(row["avg_rate"]) if row and row["avg_rate"] else 800.0


async def get_property_crime_rate(conn: asyncpg.Connection, fsa: str) -> float:
    row = await conn.fetchrow(
        """
        SELECT AVG(rate_per_100k) AS avg_rate
        FROM crime_stats
        WHERE fsa = $1
        AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)
        AND (incident_type ILIKE '%theft%'
             OR incident_type ILIKE '%break%'
             OR incident_type ILIKE '%vehicle%')
        """,
        fsa.upper(),
    )
    return float(row["avg_rate"]) if row and row["avg_rate"] else 4000.0


async def get_all_category_scores(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    fsa: str,
) -> dict[str, int | float | tuple[float, float]]:
    """
    Runs all 10 scoring queries sequentially on one connection.
    Returns raw counts (not 0–100 scores) so callers can apply their own scaling.
    Keys: transit, groceries, dining, nightlife, schools, childcare,
          health, recreation, parks, safety (tuple of violent_rate, property_rate).
    """
    POI_CATS = [
        "groceries", "dining", "nightlife", "schools",
        "childcare", "health", "recreation", "parks",
    ]
    raw: dict[str, int | float | tuple[float, float]] = {}
    raw["transit"] = await count_transit_stops(conn, lat, lng, RADII["transit"])
    for cat in POI_CATS:
        if cat in _MULTIBAND_CATS:
            raw[cat] = await count_pois_multiband(conn, lat, lng, cat)
        else:
            raw[cat] = await count_pois_in_radius(conn, lat, lng, cat, RADII[cat])
    raw["safety"] = (
        await get_violent_crime_rate(conn, fsa),
        await get_property_crime_rate(conn, fsa),
    )
    return raw


_PERSONA_COLS = {
    "solo":    "solo_score",
    "family":  "family_score",
    "couple":  "couple_score",
    "retiree": "retiree_score",
}


async def get_fsa_scores_by_city(
    conn: asyncpg.Connection,
    city: str,
    persona: str,
    limit: int = 5,
) -> list[dict]:
    """
    Returns top `limit` postal codes in `city` ordered by `persona` score descending.
    Each dict includes `postal_code` (6-char), `fsa` (3-char), and all score columns.
    Persona is validated against a whitelist before use in the query column name.
    """
    col = _PERSONA_COLS.get(persona)
    if col is None:
        raise ValueError(f"Invalid persona '{persona}'. Choose from: {', '.join(_PERSONA_COLS)}")
    rows = await conn.fetch(
        f"SELECT * FROM fsa_scores WHERE city = $1 ORDER BY {col} DESC LIMIT $2",
        city,
        limit,
    )
    return [dict(r) for r in rows]
