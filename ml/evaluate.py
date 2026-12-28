"""Score a packaged model on the fixed evaluation data and write the metrics report.

Adapted from src/evaluate.py in the SageMaker workshop repository (see docs/ATTRIBUTION.md).
"""

import argparse
import json
from pathlib import Path
import tarfile

import joblib
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

from dataset import LABELS, load
from train import MODEL_FILE, VERSION_FILE


def open_member(archive, name):
    for member in archive.getmembers():
        if member.isfile() and member.name.removeprefix("./") == name:
            return archive.extractfile(member)
    raise ValueError(f"Missing {name} in model archive")


def score(model, version, texts, labels):
    predictions = model.predict(texts)
    report = classification_report(
        labels, predictions, labels=LABELS, output_dict=True, zero_division=0
    )
    recalls = {label: report[label]["recall"] for label in LABELS}
    return {
        "modelVersion": version,
        "evaluationRows": len(labels),
        "multiclass_classification_metrics": {
            "accuracy": {"value": accuracy_score(labels, predictions)},
            "macro_f1": {"value": report["macro avg"]["f1-score"]},
            "food_safety_recall": {"value": recalls["food_safety"]},
            "minimum_class_recall": {"value": min(recalls.values())},
            "food_safety_support": {"value": int(report["food_safety"]["support"])},
        },
        "recallByCategory": recalls,
        "confusionMatrix": {
            "labels": list(LABELS),
            "rows": confusion_matrix(labels, predictions, labels=LABELS).tolist(),
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="model.tar.gz")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()

    with tarfile.open(args.model, "r:gz") as archive:
        with open_member(archive, MODEL_FILE) as handle:
            model = joblib.load(handle)
        with open_member(archive, VERSION_FILE) as handle:
            version = handle.read().decode().strip()

    result = score(model, version, *load(args.data))
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
