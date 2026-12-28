"""The model registration gate.

config/gate.json is the only place where thresholds are defined. The local test calls
check() directly. The cloud pipeline reads the same file when its definition is built, so
both use identical criteria.
"""

import json
from pathlib import Path

GATE_FILE = Path(__file__).resolve().parents[1] / "config" / "gate.json"

# Report metric -> threshold name in config/gate.json
CRITERIA = {
    "food_safety_recall": "minimum_food_safety_recall",
    "macro_f1": "minimum_macro_f1",
    "minimum_class_recall": "minimum_class_recall",
    "food_safety_support": "minimum_food_safety_support",
}


def thresholds(path=GATE_FILE):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def check(metrics, limits):
    """Return the list of failed criteria. An empty list means the model may be registered."""
    failures = []
    for metric, limit_name in CRITERIA.items():
        value, limit = metrics[metric]["value"], limits[limit_name]
        if value < limit:
            failures.append(f"{metric} is {value:.3f}, required at least {limit}")
    return failures
