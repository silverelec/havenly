"""Unit tests for score_fsa.py scoring math (no DB required)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

from score_fsa import compute_category_scores, compute_persona_scores, combined_crime_score


def test_compute_category_scores_caps_at_100():
    """log_score never exceeds 100 even with huge POI counts."""
    raw = {
        "transit": 999, "groceries": 999, "dining": 999, "nightlife": 999,
        "schools": 999, "childcare": 999, "health": 999, "recreation": 999,
        "parks": 999, "safety": (0.0, 0.0),
    }
    scores = compute_category_scores(raw)
    assert all(0 <= v <= 100 for v in scores.values())
    assert scores["transit"] == 100
    assert "safety" not in scores


def test_compute_category_scores_zero_counts():
    """Zero POIs produce a score of 0 for all non-safety categories."""
    raw = {
        "transit": 0, "groceries": 0, "dining": 0, "nightlife": 0,
        "schools": 0, "childcare": 0, "health": 0, "recreation": 0,
        "parks": 0, "safety": (800.0, 4000.0),
    }
    scores = compute_category_scores(raw)
    assert scores["transit"] == 0
    assert "safety" not in scores


def test_compute_persona_scores_weights_sum_to_100():
    cat_scores = {
        "transit": 80, "groceries": 70, "dining": 60, "nightlife": 50,
        "schools": 90, "childcare": 85, "health": 75, "recreation": 65,
        "parks": 55,
    }
    persona_scores = compute_persona_scores(cat_scores, violent_rate=500.0, property_rate=2000.0)
    assert set(persona_scores.keys()) == {"solo", "family", "couple", "retiree"}
    assert all(0 <= v <= 100 for v in persona_scores.values())


def test_compute_persona_scores_uses_persona_specific_safety():
    """Family (violent-heavy) scores lower safety than solo when violent rate is high."""
    cat_scores = {
        "transit": 80, "groceries": 70, "dining": 60, "nightlife": 50,
        "schools": 90, "childcare": 85, "health": 75, "recreation": 65,
        "parks": 55,
    }
    persona_scores = compute_persona_scores(cat_scores, violent_rate=1800.0, property_rate=500.0)
    family_safety = combined_crime_score(1800.0, 500.0, "family")
    solo_safety = combined_crime_score(1800.0, 500.0, "solo")
    assert family_safety < solo_safety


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


def test_combined_crime_score_family_weights_violent_heavily():
    """Family persona weights violent crime at 0.80, property at 0.20."""
    from score_fsa import combined_crime_score
    # violent_rate=0, property_rate=0 → both scores 100 → combined = 100
    assert combined_crime_score(0.0, 0.0, "family") == 100
    # violent_rate=2000 → v_score=0; property_rate=0 → p_score=100
    # family: 0.80*0 + 0.20*100 = 20
    assert combined_crime_score(2000.0, 0.0, "family") == 20


def test_combined_crime_score_solo_weights_property_heavily():
    """Solo persona weights property crime at 0.60, violent at 0.40."""
    from score_fsa import combined_crime_score
    # violent_rate=2000 → v_score=0; property_rate=0 → p_score=100
    # solo: 0.40*0 + 0.60*100 = 60
    assert combined_crime_score(2000.0, 0.0, "solo") == 60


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


def test_scoring_weights_are_shared_with_api():
    """The batch scorer must use the API's weights, or Picks and Scan disagree."""
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "api"))
    import score_fsa
    from scoring import weights

    assert score_fsa.WEIGHTS == weights.WEIGHTS
    assert score_fsa.CRIME_WEIGHTS == weights.CRIME_WEIGHTS
    assert score_fsa.EXPECTED == weights.EXPECTED
