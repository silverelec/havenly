"""Persona weight profiles (must sum to 1.0 per persona)."""

WEIGHTS: dict[str, dict[str, float]] = {
    "family": {
        "transit":     0.10,
        "groceries":   0.15,
        "dining":      0.05,
        "nightlife":   0.00,
        "schools":     0.20,
        "childcare":   0.15,
        "health":      0.10,
        "recreation":  0.05,
        "parks":       0.10,
        "safety":      0.10,
    },
    "solo": {
        "transit":     0.15,
        "groceries":   0.10,
        "dining":      0.20,
        "nightlife":   0.20,
        "schools":     0.00,
        "childcare":   0.00,
        "health":      0.10,
        "recreation":  0.15,
        "parks":       0.05,
        "safety":      0.05,
    },
    "couple": {
        "transit":     0.15,
        "groceries":   0.10,
        "dining":      0.20,
        "nightlife":   0.15,
        "schools":     0.00,
        "childcare":   0.00,
        "health":      0.10,
        "recreation":  0.15,
        "parks":       0.10,
        "safety":      0.05,
    },
    "retiree": {
        "transit":     0.15,
        "groceries":   0.20,
        "dining":      0.10,
        "nightlife":   0.00,
        "schools":     0.00,
        "childcare":   0.00,
        "health":      0.25,
        "recreation":  0.15,
        "parks":       0.05,
        "safety":      0.10,
    },
}

CRIME_WEIGHTS: dict[str, dict[str, float]] = {
    "family":  {"violent": 0.80, "property": 0.20},
    "solo":    {"violent": 0.40, "property": 0.60},
    "couple":  {"violent": 0.40, "property": 0.60},
    "retiree": {"violent": 0.80, "property": 0.20},
}

# Expected POI counts for 0-100 log_score per category (safety excluded — not a POI count)
EXPECTED: dict[str, float] = {
    "transit":    5.0,  # weighted transit points (subway=3.0, bus=1.0, other=0.5)
    "groceries":  3,
    "dining":    20,
    "nightlife":  8,
    "schools":    4,
    "childcare":  3,
    "health":     6,
    "recreation": 4,
    "parks":      3,
}
