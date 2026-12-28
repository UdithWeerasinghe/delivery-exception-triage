"""Load and validate labelled delivery reports. Shared by training and evaluation."""

import csv

LABELS = (
    "billing_dispute",
    "damaged_goods",
    "food_safety",
    "late_delivery",
    "missing_or_wrong_items",
)
MINIMUM_ROWS_PER_LABEL = 10


def load(path):
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    texts, labels = [], []
    for number, row in enumerate(rows, start=2):
        text, label = (row.get("text") or "").strip(), (row.get("label") or "").strip()
        if not text:
            raise ValueError(f"{path}:{number} has an empty text")
        if label not in LABELS:
            raise ValueError(f"{path}:{number} has an unknown label: {label!r}")
        texts.append(text)
        labels.append(label)
    for label in LABELS:
        if labels.count(label) < MINIMUM_ROWS_PER_LABEL:
            raise ValueError(f"{path} needs at least {MINIMUM_ROWS_PER_LABEL} rows for {label}")
    return texts, labels
