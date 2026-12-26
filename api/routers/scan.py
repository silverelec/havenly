"""
GET /api/scan?postal=V6B1A1&persona=solo
Returns full scorecard JSON.
"""
from __future__ import annotations

import re
import time
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

from db.connection import get_pool
from db.queries import get_all_category_scores
from geocoding import resolve_postal
from scoring.engine import compute_overall, score_colour, log_score, invert_crime_score, combined_crime_score, generate_verdict
from scoring.weights import WEIGHTS, EXPECTED

router = APIRouter()

PERSONAS = list(WEIGHTS.keys())

CATEGORY_META = [
    {"id": "transit",     "name": "Transit & Mobility",              "icon": "/icons/transit.png"},
    {"id": "groceries",   "name": "Groceries & Errands",             "icon": "/icons/grocery.png"},
    {"id": "dining",      "name": "Dining & Cafes",                  "icon": "/icons/dining.png"},
    {"id": "nightlife",   "name": "Nightlife & Entertainment",       "icon": "/icons/nightlife.png"},
    {"id": "schools",     "name": "Schools",                         "icon": "/icons/transit.png"},
    {"id": "childcare",   "name": "Childcare",                       "icon": "/icons/family.png"},
    {"id": "health",      "name": "Health & Medical",                "icon": "/icons/hospital.png"},
    {"id": "recreation",  "name": "Recreation, Fitness & Libraries", "icon": "/icons/recreation.png"},
    {"id": "parks",       "name": "Parks & Green Space",             "icon": "/icons/park.png"},
    {"id": "safety",      "name": "Safety",                          "icon": "/icons/safety.png"},
]

# Full BC postal code, after spaces and hyphens are removed.
BC_POSTAL = re.compile(r"V[0-9][A-Z][0-9][A-Z][0-9]")

# Postal-level in-memory cache. Key: "{postal_code}:{persona}".
_cache: dict[str, tuple[ScanResponse, float]] = {}
CACHE_TTL = 86_400  # 24 hours — matches ETL cadence
CACHE_MAX = 10_000  # oldest entry is dropped beyond this


def clean_postal(postal: str) -> str:
    """Normalise a postal code, raising 400 unless it is a full BC code."""
    cleaned = re.sub(r"[\s-]", "", postal).upper()
    if not cleaned.startswith("V"):
        raise HTTPException(400, "Only BC postal codes (starting with V) are supported.")
    if not BC_POSTAL.fullmatch(cleaned):
        raise HTTPException(400, "Enter a full BC postal code, like V6B 1A1.")
    return cleaned


def _cache_get(key: str) -> ScanResponse | None:
    entry = _cache.get(key)
    if entry and time.time() - entry[1] < CACHE_TTL:
        return entry[0]
    return None


def _cache_set(key: str, value: ScanResponse) -> None:
    _cache.pop(key, None)  # re-insert so a refreshed key counts as newest
    _cache[key] = (value, time.time())
    while len(_cache) > CACHE_MAX:
        del _cache[next(iter(_cache))]


class CategoryResult(BaseModel):
    id: str
    name: str
    icon: str
    score: int
    colour: str
    annotation: str


class ScanResponse(BaseModel):
    postal: str
    fsa: str
    neighbourhood: str
    city: str
    lat: float
    lng: float
    persona: str
    overall_score: int
    verdict: str
    categories: list[CategoryResult]
    persona_scores: dict[str, int]


@router.get("/scan", response_model=ScanResponse)
async def scan_neighbourhood(
    postal: str = Query(..., max_length=16, description="BC postal code, e.g. V6B1A1"),
    persona: str = Query("solo", description="family | solo | couple | retiree"),
):
    if persona not in PERSONAS:
        raise HTTPException(400, f"Invalid persona. Choose from: {', '.join(PERSONAS)}")

    postal_clean = clean_postal(postal)
    fsa = postal_clean[:3]
    cache_key = f"{postal_clean}:{persona}"

    cached = _cache_get(cache_key)
    if cached:
        return cached

    pool = await get_pool()
    async with pool.acquire() as conn:
        centroid = await resolve_postal(conn, postal_clean)
        raw_counts = await get_all_category_scores(conn, centroid["lat"], centroid["lng"], fsa)

    # Non-safety category scores (same for all personas)
    category_scores: dict[str, int] = {}
    for cat in ["transit", "groceries", "dining", "nightlife", "schools",
                "childcare", "health", "recreation", "parks"]:
        category_scores[cat] = log_score(raw_counts[cat], EXPECTED[cat])

    violent_rate, property_rate = raw_counts["safety"]

    # Persona-weighted overall scores (safety is persona-specific)
    persona_scores: dict[str, int] = {}
    for p in PERSONAS:
        p_cat_scores = {**category_scores, "safety": combined_crime_score(violent_rate, property_rate, p)}
        persona_scores[p] = compute_overall(p_cat_scores, p)
    overall = persona_scores[persona]

    # Safety score for the requested persona (used in category display)
    category_scores["safety"] = combined_crime_score(violent_rate, property_rate, persona)

    # Best/worst among categories that have non-zero weight for this persona
    weights = WEIGHTS[persona]
    active = {cat: category_scores[cat] for cat in category_scores if weights.get(cat, 0) > 0}
    best = max(active, key=active.get)
    worst = min(active, key=active.get)

    # Build category list
    categories = []
    for meta in CATEGORY_META:
        cat_id = meta["id"]
        score = category_scores[cat_id]
        if cat_id == "safety":
            v_score = invert_crime_score(violent_rate, max_rate=2000)
            p_score = invert_crime_score(property_rate, max_rate=8000)
            annotation = f"Violent: {v_score} · Property: {p_score}"
        else:
            annotation = f"{int(raw_counts[cat_id])} nearby"
        categories.append(CategoryResult(
            id=cat_id,
            name=meta["name"],
            icon=meta["icon"],
            score=score,
            colour=score_colour(score),
            annotation=annotation,
        ))

    city_name = centroid.get("city") or ""
    response = ScanResponse(
        postal=postal_clean,
        fsa=fsa,
        neighbourhood=f"{city_name} \u00b7 {fsa}" if city_name else fsa,
        city=city_name,
        lat=centroid["lat"],
        lng=centroid["lng"],
        persona=persona,
        overall_score=overall,
        verdict=generate_verdict(overall, persona, best, worst),
        categories=categories,
        persona_scores=persona_scores,
    )

    _cache_set(cache_key, response)
    return response
