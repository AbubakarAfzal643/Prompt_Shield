"""TF-IDF + logistic regression attack-probability model."""

from __future__ import annotations

import csv
from pathlib import Path

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from app.config import MODEL_PATH, TRAIN_CSV


class InjectionClassifier:
    def __init__(self, vectorizer: TfidfVectorizer, model: LogisticRegression, rows: int):
        self.vectorizer = vectorizer
        self.model = model
        self.rows = rows

    def predict_proba(self, text: str) -> float:
        if not text or not text.strip():
            return 0.0
        matrix = self.vectorizer.transform([text])
        proba = self.model.predict_proba(matrix)[0]
        classes = list(self.model.classes_)
        index = classes.index("attack")
        return round(float(proba[index]), 4)


_classifier: InjectionClassifier | None = None


def _read_training_rows(path: Path) -> tuple[list[str], list[str]]:
    texts: list[str] = []
    labels: list[str] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            text = (row.get("text") or "").strip()
            label = (row.get("label") or "").strip()
            if not text or label not in {"benign", "attack"}:
                continue
            texts.append(text)
            labels.append(label)
    if len(texts) < 20:
        raise RuntimeError(f"Training file {path} does not contain enough labelled rows.")
    return texts, labels


def train_and_save(csv_path: Path = TRAIN_CSV, model_path: Path = MODEL_PATH) -> InjectionClassifier:
    texts, labels = _read_training_rows(csv_path)
    vectorizer = TfidfVectorizer(
        lowercase=True,
        ngram_range=(1, 2),
        min_df=1,
        max_df=0.95,
        sublinear_tf=True,
        max_features=12000,
        strip_accents="unicode",
    )
    model = LogisticRegression(
        C=2.0,
        class_weight="balanced",
        max_iter=2000,
        solver="liblinear",
        random_state=7,
    )
    matrix = vectorizer.fit_transform(texts)
    model.fit(matrix, labels)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    artifact = {
        "vectorizer": vectorizer,
        "model": model,
        "rows": len(texts),
        "version": 1,
    }
    joblib.dump(artifact, model_path)
    classifier = InjectionClassifier(vectorizer, model, len(texts))
    global _classifier
    _classifier = classifier
    return classifier


def load_classifier(model_path: Path = MODEL_PATH) -> InjectionClassifier:
    global _classifier
    if _classifier is not None:
        return _classifier
    if not model_path.exists():
        return train_and_save()
    artifact = joblib.load(model_path)
    _classifier = InjectionClassifier(
        artifact["vectorizer"],
        artifact["model"],
        int(artifact.get("rows", 0)),
    )
    return _classifier
