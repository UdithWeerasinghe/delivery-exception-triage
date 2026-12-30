"""Train the delivery exception classifier and write a versioned model folder.

Adapted from src/train.py in the SageMaker workshop repository (see docs/ATTRIBUTION.md).
"""

import argparse
import os
from pathlib import Path
import tarfile

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from dataset import load

MODEL_FILE = "delivery_exception_classifier.joblib"
VERSION_FILE = "model-version.txt"

# Missing a food safety report costs far more than sending one to food safety by mistake.
CLASS_WEIGHT = {
    "billing_dispute": 1.0,
    "damaged_goods": 1.0,
    "food_safety": 2.0,
    "late_delivery": 1.0,
    "missing_or_wrong_items": 1.0,
}


def build_model():
    # Word features carry the meaning. Character features tolerate typing mistakes.
    features = FeatureUnion([
        ("words", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
        ("characters", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True)),
    ])
    classifier = LogisticRegression(C=10.0, max_iter=2000, class_weight=CLASS_WEIGHT, random_state=42)
    return Pipeline([("features", features), ("classifier", classifier)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=os.environ.get("TRAIN_DATA_PATH"))
    parser.add_argument("--model-dir", type=Path, default=os.environ.get("MODEL_DIR", "artifacts"))
    parser.add_argument("--version", default=os.environ.get("MODEL_VERSION", "local"))
    # A training job packs the model folder itself. A processing job needs this option.
    parser.add_argument("--package", type=Path, help="also write the model folder as this tar.gz")
    # SageMaker passes the word "train" as an extra argument.
    args, _ = parser.parse_known_args()
    if not args.data:
        parser.error("set --data or TRAIN_DATA_PATH")

    data = Path(args.data)
    if data.is_dir():
        # The SageMaker training channel is a folder holding exactly one CSV file.
        files = sorted(data.glob("*.csv"))
        if len(files) != 1:
            raise SystemExit(f"Expected one CSV file in {data}, found {len(files)}")
        data = files[0]

    texts, labels = load(data)
    model = build_model().fit(texts, labels)

    model_dir = Path(args.model_dir)
    model_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, model_dir / MODEL_FILE)
    (model_dir / VERSION_FILE).write_text(f"{args.version}\n", encoding="utf-8")
    if args.package:
        args.package.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(args.package, "w:gz") as archive:
            for name in (MODEL_FILE, VERSION_FILE):
                archive.add(model_dir / name, arcname=name)
    print(f"Trained version {args.version} on {len(texts)} rows from {data.name}")


if __name__ == "__main__":
    main()
