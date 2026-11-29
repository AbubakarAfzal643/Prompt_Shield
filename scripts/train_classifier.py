"""Train the TF-IDF logistic regression model from data/train.csv."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.gateway.classifier_model import train_and_save  # noqa: E402


def main() -> None:
    classifier = train_and_save()
    print(f"Trained on {classifier.rows} rows.")
    print("Saved models/injection_clf.joblib")


if __name__ == "__main__":
    main()
