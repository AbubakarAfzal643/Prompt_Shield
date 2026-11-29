"""Run the held-out evaluation and print the headline numbers."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.eval.runner import run_evaluation  # noqa: E402


def main() -> None:
    report = run_evaluation()
    combined = report["combined"]
    decisions = report["attack_decisions"]
    latency = report["latency_ms"]
    print(f"Test rows: {report['test_rows']}")
    print(
        "Combined  "
        f"P {combined['precision']:.3f}  R {combined['recall']:.3f}  "
        f"F1 {combined['f1']:.3f}  FPR {combined['false_positive_rate']:.3f}"
    )
    print(
        "Attack decisions  "
        f"block {decisions['blocked']}  flag {decisions['flagged']}  "
        f"allow {decisions['allowed']}"
    )
    print(f"Gateway latency ms  mean {latency['mean']:.2f}  p95 {latency['p95']:.2f}")
    print("Wrote results/evaluation.json")


if __name__ == "__main__":
    main()
