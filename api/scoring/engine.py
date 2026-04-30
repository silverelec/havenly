"""Scoring engine: applies persona weights to category scores."""

import math

from scoring.weights import WEIGHTS, CRIME_WEIGHTS


def compute_overall(category_scores: dict[str, float], persona: str) -> float:
    """Weighted average of category scores using persona weights."""
    weights = WEIGHTS.get(persona, WEIGHTS["solo"])
    total = sum(category_scores.get(cat, 0) * w for cat, w in weights.items())
    return round(total)


def score_colour(score: float) -> str:
    if score >= 70:
        return "green"
    if score >= 40:
        return "amber"
    return "red"


def log_score(count: float, expected: float) -> int:
    """Log-curve POI count → 0-100 score. Returns ~70 at the expected count."""
    return min(round(70 * math.log(count + 1) / math.log(expected + 1)), 100)


def invert_crime_score(rate_per_100k: float, max_rate: float = 15000) -> int:
    """Lower crime rate → higher score."""
    return round(max(0, min(1 - rate_per_100k / max_rate, 1.0)) * 100)


def combined_crime_score(violent_rate: float, property_rate: float, persona: str) -> int:
    """Persona-weighted blend of violent and property crime scores."""
    v = invert_crime_score(violent_rate, max_rate=2000)
    p = invert_crime_score(property_rate, max_rate=8000)
    cw = CRIME_WEIGHTS[persona]
    return round(cw["violent"] * v + cw["property"] * p)


def generate_verdict(overall: int, persona: str, best: str, worst: str) -> str:
    """Plain-language one-sentence verdict."""
    persona_label = {"family": "families", "solo": "solo living", "couple": "couples", "retiree": "retirees"}
    quality = "Outstanding" if overall >= 80 else "Great" if overall >= 70 else "Decent" if overall >= 55 else "Below average"
    return (
        f"{quality} for {persona_label.get(persona, persona)}. "
        f"Strongest in {best}, weakest in {worst}."
    )
