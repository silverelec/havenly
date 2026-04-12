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

# OSM tags per category (used in poi_points.category column after ETL)
CATEGORY_TAGS: dict[str, list[str]] = {
    "groceries":  ["supermarket", "convenience", "pharmacy"],
    "dining":     ["restaurant", "cafe", "fast_food"],
    "nightlife":  ["bar", "nightclub", "cinema", "theatre"],
    "schools":    ["school"],
    "childcare":  ["childcare", "kindergarten"],
    "health":     ["hospital", "clinic", "doctors", "dentist"],
    "recreation": ["fitness_centre", "community_centre", "library", "sports_centre"],
    "parks":      ["park", "nature_reserve", "dog_park"],
}


async def get_postal_centroid(conn: asyncpg.Connection, postal: str) -> dict | None:
    row = await conn.fetchrow(
        "SELECT lat, lng, city FROM postal_centroids WHERE fsa = LEFT($1, 3)",
        postal.upper().replace(" ", ""),
    )
    return dict(row) if row else None


async def count_pois_in_radius(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    categories: list[str],
    radius_m: int,
) -> int:
    placeholders = ", ".join(f"${i+3}" for i in range(len(categories)))
    query = f"""
        SELECT COUNT(*) FROM poi_points
        WHERE category = ANY(ARRAY[{placeholders}])
        AND ST_DWithin(
            geom,
            ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography,
            ${ len(categories) + 3 }
        )
    """
    return await conn.fetchval(query, lat, lng, *categories, radius_m)


async def count_transit_stops(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    radius_m: int = 500,
) -> int:
    return await conn.fetchval(
        """
        SELECT COUNT(*) FROM transit_stops
        WHERE ST_DWithin(
            geom,
            ST_SetSRID(ST_MakePoint($2, $1), 4326)::geography,
            $3
        )
        """,
        lat, lng, radius_m,
    )


async def get_crime_rate(conn: asyncpg.Connection, fsa: str) -> float:
    """Returns average crime rate per 100k for FSA (latest year)."""
    row = await conn.fetchrow(
        """
        SELECT AVG(rate_per_100k) as avg_rate
        FROM crime_stats
        WHERE fsa = $1
        AND year = (SELECT MAX(year) FROM crime_stats WHERE fsa = $1)
        """,
        fsa.upper(),
    )
    return float(row["avg_rate"]) if row and row["avg_rate"] else 5000.0


async def get_all_category_scores(
    conn: asyncpg.Connection,
    lat: float,
    lng: float,
    fsa: str,
) -> dict[str, int | float]:
    """
    Runs all 10 scoring queries sequentially on one connection.
    Returns raw counts (not 0–100 scores) so callers can apply their own scaling.
    Keys: transit, groceries, dining, nightlife, schools, childcare,
          health, recreation, parks, safety (crime rate per 100k).
    """
    POI_CATS = [
        "groceries", "dining", "nightlife", "schools",
        "childcare", "health", "recreation", "parks",
    ]
    raw: dict[str, int | float] = {}
    raw["transit"] = await count_transit_stops(conn, lat, lng, RADII["transit"])
    for cat in POI_CATS:
        raw[cat] = await count_pois_in_radius(conn, lat, lng, CATEGORY_TAGS[cat], RADII[cat])
    raw["safety"] = await get_crime_rate(conn, fsa)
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
    Returns top `limit` FSAs in `city` ordered by `persona` score descending.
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
