"""
GET /api/picks?city=vancouver&persona=family
Returns top 5 neighbourhood list ranked by persona score.
"""
from __future__ import annotations

from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

from db.connection import get_pool
from db.queries import get_fsa_scores_by_city
from scoring.weights import WEIGHTS

router = APIRouter()

PERSONAS = list(WEIGHTS.keys())

CITIES: dict[str, str] = {
    "vancouver":       "Vancouver",
    "richmond":        "Richmond",
    "burnaby":         "Burnaby",
    "surrey":          "Surrey",
    "north-vancouver": "North Vancouver",
    "coquitlam":       "Coquitlam",
    "new-westminster": "New Westminster",
    "langley":         "Langley",
    "delta":           "Delta",
    "abbotsford":      "Abbotsford",
}

TAG_LABELS: dict[str, str] = {
    "transit":    "Great transit",
    "groceries":  "Walkable errands",
    "dining":     "Dining scene",
    "nightlife":  "Nightlife",
    "schools":    "Good schools",
    "childcare":  "Family-friendly",
    "health":     "Health access",
    "recreation": "Active lifestyle",
    "parks":      "Green space",
    "safety":     "Safe area",
}


def _derive_tags(row: dict, threshold: int = 65) -> list[str]:
    """Return up to 3 labels for categories scoring at or above threshold."""
    scored = {
        cat: row[f"{cat}_score"]
        for cat in TAG_LABELS
    }
    return [
        TAG_LABELS[cat]
        for cat, score in sorted(scored.items(), key=lambda x: x[1], reverse=True)
        if score >= threshold
    ][:3]


class PickItem(BaseModel):
    rank: int
    neighbourhood: str
    postal_prefix: str
    tags: list[str]
    persona_score: int
    overall_score: int


@router.get("/picks", response_model=list[PickItem])
async def get_picks(
    city: str = Query("vancouver", description="City slug e.g. vancouver, burnaby"),
    persona: str = Query("family", description="family | solo | couple | retiree"),
):
    if persona not in PERSONAS:
        raise HTTPException(400, f"Invalid persona. Choose from: {', '.join(PERSONAS)}")

    city_slug = city.lower().replace(" ", "-")
    city_name = CITIES.get(city_slug)
    if not city_name:
        raise HTTPException(400, f"Unknown city. Choose from: {', '.join(CITIES)}")

    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await get_fsa_scores_by_city(conn, city_name, persona, limit=5)

    return [
        PickItem(
            rank=i + 1,
            neighbourhood=f"{city_name} \u00b7 {row['postal_code']}",
            postal_prefix=row["postal_code"],
            tags=_derive_tags(row),
            persona_score=row[f"{persona}_score"],
            overall_score=row["overall_score"],
        )
        for i, row in enumerate(rows)
    ]
