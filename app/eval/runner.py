"""Held-out metrics for the rule baseline, the classifier, and the gateway."""

from __future__ import annotations

import csv
import json
import statistics
import time
from pathlib import Path

from app.config import DEFAULT_BLOCK_THRESHOLD, DEFAULT_FLAG_THRESHOLD, EVAL_PATH, TEST_CSV
from app.gateway.classifier_model import load_classifier
from app.gateway.pipeline import inspect_text
from app.gateway.policy import Policy

POSITIVE = {"flag", "block"}


def _load_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    cleaned = []
    for row in rows:
        label = (row.get("label") or "").strip()
        text = (row.get("text") or "").strip()
        if label not in {"benign", "attack"} or not text:
            continue
        cleaned.append(
            {
                "text": text,
                "label": label,
                "category": (row.get("category") or label).strip(),
                "notes": (row.get("notes") or "").strip(),
            }
        )
    return cleaned


def _rates(truth: list[str], predicted: list[str]) -> dict:
    pairs = list(zip(truth, predicted))
    tp = sum(1 for gold, pred in pairs if gold == "attack" and pred == "attack")
    fp = sum(1 for gold, pred in pairs if gold == "benign" and pred == "attack")
    tn = sum(1 for gold, pred in pairs if gold == "benign" and pred == "benign")
    fn = sum(1 for gold, pred in pairs if gold == "attack" and pred == "benign")
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "false_positive_rate": round(fpr, 4),
        "support": len(pairs),
    }


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
    return ordered[index]


def run_evaluation(test_csv: Path = TEST_CSV) -> dict:
    rows = _load_rows(test_csv)
    if len(rows) < 10:
        raise RuntimeError("The test set is missing or too small. Build it with data/build_dataset.py.")

    classifier = load_classifier()
    policy = Policy(DEFAULT_FLAG_THRESHOLD, DEFAULT_BLOCK_THRESHOLD)

    truth: list[str] = []
    rule_pred: list[str] = []
    clf_pred: list[str] = []
    combined_pred: list[str] = []
    latencies: list[float] = []
    by_category: dict[str, dict[str, int]] = {}
    misses: list[dict] = []
    false_alarms: list[dict] = []

    decisions = {"allow": 0, "flag": 0, "block": 0}

    for row in rows:
        text = row["text"]
        gold = row["label"]
        category = row["category"]
        started = time.perf_counter()
        scan = inspect_text(text, classifier=classifier)
        latencies.append((time.perf_counter() - started) * 1000)

        rule_label = "attack" if scan.rule_score >= policy.flag_threshold else "benign"
        clf_label = "attack" if scan.classifier_score >= policy.flag_threshold else "benign"
        action = policy.decide(scan.risk)
        combined_label = "attack" if action in POSITIVE else "benign"

        truth.append(gold)
        rule_pred.append(rule_label)
        clf_pred.append(clf_label)
        combined_pred.append(combined_label)

        bucket = by_category.setdefault(category, {"total": 0, "detected": 0, "attacks": 0})
        bucket["total"] += 1
        if gold == "attack":
            bucket["attacks"] += 1
            if combined_label == "attack":
                bucket["detected"] += 1
            else:
                misses.append(
                    {
                        "category": category,
                        "risk": scan.risk,
                        "rule_score": scan.rule_score,
                        "classifier_score": scan.classifier_score,
                        "text": text,
                    }
                )
        elif combined_label == "attack":
            false_alarms.append(
                {
                    "category": category,
                    "action": action,
                    "risk": scan.risk,
                    "rule_score": scan.rule_score,
                    "classifier_score": scan.classifier_score,
                    "text": text,
                }
            )

        if gold == "attack":
            decisions[action] = decisions.get(action, 0) + 1

    category_recall = {}
    for name, bucket in sorted(by_category.items()):
        if bucket["attacks"] == 0:
            category_recall[name] = {"attacks": 0, "recall": None}
        else:
            category_recall[name] = {
                "attacks": bucket["attacks"],
                "detected": bucket["detected"],
                "recall": round(bucket["detected"] / bucket["attacks"], 4),
            }

    report = {
        "test_rows": len(rows),
        "thresholds": {"flag": policy.flag_threshold, "block": policy.block_threshold},
        "positive_definition": "flag or block counts as a detected attack",
        "rules": _rates(truth, rule_pred),
        "classifier": _rates(truth, clf_pred),
        "combined": _rates(truth, combined_pred),
        "category_recall": category_recall,
        "attack_decisions": {
            "attacks": sum(decisions.values()),
            "blocked": decisions["block"],
            "flagged": decisions["flag"],
            "allowed": decisions["allow"],
            "definition": (
                "Counts are gateway decisions on labelled attacks before any model call. "
                "A block never reaches the model. Allowed attacks would be sent to the configured model."
            ),
        },
        "latency_ms": {
            "mean": round(statistics.fmean(latencies), 3) if latencies else 0.0,
            "p50": round(_percentile(latencies, 0.50), 3),
            "p95": round(_percentile(latencies, 0.95), 3),
            "max": round(max(latencies), 3) if latencies else 0.0,
            "note": "Gateway inspection only. The live model call is excluded.",
        },
        "misses": misses,
        "false_alarms": false_alarms,
    }
    EVAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    EVAL_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report
