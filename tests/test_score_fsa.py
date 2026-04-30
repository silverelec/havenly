"""Unit tests for score_fsa.py scoring math (no DB required)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from score_fsa import compute_category_scores, compute_persona_scores


def test_compute_category_scores_caps_at_100():
    """log_score never exceeds 100 even with huge POI counts."""
    raw = {
        "transit": 999, "groceries": 999, "dining": 999, "nightlife": 999,
        "schools": 999, "childcare": 999, "health": 999, "recreation": 999,
        "parks": 999, "safety": 0.0,
    }
    scores = compute_category_scores(raw)
    assert all(0 <= v <= 100 for v in scores.values())
    assert scores["transit"] == 100
    assert scores["safety"] == 100  # 0 crime → max safety score


def test_compute_category_scores_zero_counts():
    """Zero POIs and max crime rate produce score of 0."""
    raw = {
        "transit": 0, "groceries": 0, "dining": 0, "nightlife": 0,
        "schools": 0, "childcare": 0, "health": 0, "recreation": 0,
        "parks": 0, "safety": 15000.0,
    }
    scores = compute_category_scores(raw)
    assert scores["transit"] == 0
    assert scores["safety"] == 0


def test_compute_persona_scores_weights_sum_to_100():
    """Persona scores are in 0–100 and reflect persona weights."""
    cat_scores = {
        "transit": 80, "groceries": 70, "dining": 60, "nightlife": 50,
        "schools": 90, "childcare": 85, "health": 75, "recreation": 65,
        "parks": 55, "safety": 70,
    }
    persona_scores = compute_persona_scores(cat_scores)
    assert set(persona_scores.keys()) == {"solo", "family", "couple", "retiree"}
    assert all(0 <= v <= 100 for v in persona_scores.values())
    # family weights schools (0.20) + childcare (0.15) heavily → higher family score
    assert persona_scores["family"] > persona_scores["solo"]


def test_log_score_at_expected_returns_70():
    """At exactly the expected count, log_score must return 70."""
    from score_fsa import log_score
    assert log_score(5, 5) == 70


def test_log_score_zero_input_returns_0():
    """Zero POIs → score of 0."""
    from score_fsa import log_score
    assert log_score(0, 5) == 0


def test_log_score_large_count_caps_at_100():
    """log_score never exceeds 100 for any count."""
    from score_fsa import log_score
    assert log_score(10_000, 5) == 100


def test_normalise_scores_by_city():
    """Normalises 10 category scores to city-level percentiles; persona scores untouched."""
    from score_fsa import normalise_scores

    def _row(fsa, city, transit, solo=70):
        return {
            "fsa": fsa, "city": city,
            "transit_score": transit, "groceries_score": 50,
            "dining_score": 50, "nightlife_score": 50, "schools_score": 50,
            "childcare_score": 50, "health_score": 50, "recreation_score": 50,
            "parks_score": 50, "safety_score": 50,
            "solo_score": solo, "family_score": 65, "couple_score": 68,
            "retiree_score": 62, "overall_score": 66,
        }

    rows = [
        _row("V1A", "Vancouver", transit=20, solo=70),
        _row("V1B", "Vancouver", transit=50, solo=80),
        _row("V1C", "Vancouver", transit=80, solo=60),
        _row("V9A", "Victoria", transit=30, solo=55),
    ]
    result = normalise_scores(rows)
    by_fsa = {r["fsa"]: r for r in result}

    # transit: [20,50,80] within Vancouver
    assert by_fsa["V1A"]["transit_score"] == 0   # 0 below → 0/3*100 = 0
    assert by_fsa["V1B"]["transit_score"] == 33  # 1 below → round(1/3*100) = 33
    assert by_fsa["V1C"]["transit_score"] == 67  # 2 below → round(2/3*100) = 67
    # Victoria FSA normalised independently (1 FSA → always 0)
    assert by_fsa["V9A"]["transit_score"] == 0
    # Persona scores must NOT be altered
    assert by_fsa["V1A"]["solo_score"] == 70
    assert by_fsa["V1B"]["solo_score"] == 80
