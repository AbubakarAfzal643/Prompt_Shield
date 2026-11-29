"""Map a risk score onto allow, flag, or block."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Policy:
    flag_threshold: float = 0.42
    block_threshold: float = 0.70

    def decide(self, risk: float) -> str:
        if risk >= self.block_threshold:
            return "block"
        if risk >= self.flag_threshold:
            return "flag"
        return "allow"


def combine_risk(rule_score: float, classifier_score: float) -> float:
    """Either layer can raise the score. Agreement adds a small bump."""
    risk = max(rule_score, classifier_score)
    if rule_score >= 0.50 and classifier_score >= 0.50:
        risk = min(1.0, risk + 0.05)
    return round(risk, 4)
