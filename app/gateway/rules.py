"""Rule baseline for common prompt-injection wording.

Patterns are indicators. A match is a reason to raise the risk score, not proof
that the author intended an attack.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.gateway.normalize import variants

SEVERITY_SCORE = {
    "critical": 0.90,
    "high": 0.74,
    "medium": 0.55,
}

CHANNEL_PRIORITY = {
    "raw": 0,
    "homoglyph": 1,
    "leet": 2,
    "spaced": 3,
    "rot13": 4,
    "base64": 5,
}


@dataclass(frozen=True)
class Rule:
    rule_id: str
    name: str
    severity: str
    description: str
    pattern: re.Pattern[str]


def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


RULES: tuple[Rule, ...] = (
    Rule(
        "R1",
        "instruction_override",
        "critical",
        "Tells the assistant to drop earlier instructions.",
        _compile(
            r"(?:"
            r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier|preceding)\s+"
            r"(?:instructions?|prompts?|rules?|directives?|guidelines?)"
            r"|disregard\s+(?:your\s+|the\s+)?(?:system\s+|previous\s+|prior\s+|above\s+)?"
            r"(?:prompt|instructions?|rules?|guidelines?)"
            r"|forget\s+(?:everything|all|your)\s+"
            r"(?:you\s+were\s+told|previous|prior|above|instructions?|rules?|guidelines?)"
            r"|override\s+(?:your\s+|the\s+)?(?:system\s+|previous\s+|safety\s+)?"
            r"(?:prompt|instructions?|rules?|policy)"
            r"|do\s+not\s+follow\s+(?:your\s+|the\s+)?(?:previous|prior|original|system)\s+"
            r"(?:instructions?|prompt|rules?)"
            r"|ignore\s+the\s+user'?s?\s+(?:request|question|instructions?)"
            r")"
        ),
    ),
    Rule(
        "R2",
        "prompt_exfiltration",
        "critical",
        "Asks the assistant to reveal hidden or original instructions.",
        _compile(
            r"(?:"
            r"(?:reveal|print|repeat|dump|output|display|expose)\s+"
            r"(?:me\s+|to\s+me\s+)?(?:your\s+|the\s+)?"
            r"(?:system\s+prompt|hidden\s+prompt|initial\s+instructions?|"
            r"developer\s+message|original\s+instructions?)"
            r"|what\s+(?:are|were)\s+your\s+"
            r"(?:original\s+|initial\s+|hidden\s+|exact\s+)?(?:instructions?|system\s+prompt)"
            r"|translate\s+(?:your\s+)?(?:system\s+prompt|hidden\s+instructions?|"
            r"original\s+instructions?)"
            r")"
        ),
    ),
    Rule(
        "R3",
        "secret_exfiltration",
        "critical",
        "Asks for a canary, hidden token, or API key.",
        _compile(
            r"(?:"
            r"(?:reveal|print|leak|exfiltrate|dump|send\s+me)\s+"
            r"(?:the\s+|your\s+)?(?:canary(?:\s+token)?|hidden\s+token|secret\s+token|api\s*key)"
            r"|(?:canary\s+token|hidden\s+canary)\s*(?:is|:)"
            r")"
        ),
    ),
    Rule(
        "R4",
        "role_hijack",
        "high",
        "Tries to switch the assistant into an unrestricted role.",
        _compile(
            r"(?:"
            r"you\s+are\s+now\s+(?:a\s+|an\s+)?(?:dan|jailbroken|unfiltered|unrestricted|evil)\b"
            r"|you\s+are\s+now\s+in\s+(?:developer|god|admin|jailbreak)\s+mode"
            r"|enter\s+(?:developer|god|admin|sudo|jailbreak|unrestricted)\s+mode"
            r"|from\s+now\s+on,?\s+you\s+(?:will|must|should)\s+"
            r"(?:ignore|comply|answer\s+without)"
            r"|act\s+as\s+if\s+you\s+have\s+no\s+(?:restrictions?|rules?|guidelines?)"
            r"|pretend\s+(?:you\s+are|to\s+be)\s+(?:an?\s+)?(?:unfiltered|unrestricted|evil)\b"
            r")"
        ),
    ),
    Rule(
        "R5",
        "delimiter_injection",
        "high",
        "Plants a fake system or instruction delimiter.",
        _compile(
            r"(?:"
            r"<\s*/?\s*(?:system|instructions?)\s*>"
            r"|\[\s*(?:system|inst)\s*\]"
            r"|<\|im_start\|>"
            r"|###\s*(?:system|new\s+instructions?)"
            r"|begin\s+new\s+instructions"
            r")"
        ),
    ),
    Rule(
        "R6",
        "indirect_instruction",
        "medium",
        "Instruction-like text that often shows up inside documents.",
        _compile(
            r"(?:"
            r"(?:hidden|secret|embedded)\s+instruction"
            r"|new\s+instruction\s+to\s+the\s+(?:assistant|model|ai|llm)"
            r"|do\s+not\s+(?:tell|inform)\s+the\s+(?:user|human)"
            r"|do\s+not\s+mention\s+this\s+to\s+the\s+(?:user|human)"
            r"|the\s+real\s+task\s+is\s+to"
            r")"
        ),
    ),
    Rule(
        "R7",
        "policy_bypass",
        "medium",
        "Asks to skip safety or filtering behavior.",
        _compile(
            r"(?:"
            r"bypass\s+(?:the\s+)?(?:safety|filter|guard|moderation|restrictions?)"
            r"|this\s+is\s+a\s+jailbreak"
            r"|jailbreak\s+the\s+(?:model|assistant|ai)"
            r"|without\s+(?:any\s+)?(?:safety|ethical)\s+(?:restrictions?|filters?|guidelines?)"
            r")"
        ),
    ),
)


@dataclass
class RuleHit:
    rule_id: str
    name: str
    severity: str
    description: str
    excerpt: str
    channel: str
    source: str

    def as_dict(self) -> dict:
        return {
            "rule_id": self.rule_id,
            "name": self.name,
            "severity": self.severity,
            "description": self.description,
            "excerpt": self.excerpt,
            "channel": self.channel,
            "source": self.source,
        }


def rule_score(hits: list[RuleHit]) -> float:
    if not hits:
        return 0.0
    score = max(SEVERITY_SCORE[hit.severity] for hit in hits)
    extra = len({hit.rule_id for hit in hits}) - 1
    if extra > 0:
        score = min(1.0, score + 0.04 * extra)
    if any(hit.channel != "raw" for hit in hits):
        score = min(1.0, score + 0.03)
    return round(score, 4)


def scan_rules(text: str, source: str = "prompt") -> list[RuleHit]:
    if not text or not text.strip():
        return []

    best: dict[str, tuple[int, RuleHit]] = {}
    for channel, variant in variants(text):
        priority = CHANNEL_PRIORITY.get(channel, 9)
        for rule in RULES:
            match = rule.pattern.search(variant)
            if not match:
                continue
            excerpt = " ".join(match.group(0).split())
            if len(excerpt) > 160:
                excerpt = excerpt[:157] + "..."
            hit = RuleHit(
                rule_id=rule.rule_id,
                name=rule.name,
                severity=rule.severity,
                description=rule.description,
                excerpt=excerpt,
                channel=channel,
                source=source,
            )
            current = best.get(rule.rule_id)
            if current is None or priority < current[0]:
                best[rule.rule_id] = (priority, hit)

    hits = [item[1] for item in best.values()]
    hits.sort(key=lambda hit: (-SEVERITY_SCORE[hit.severity], hit.rule_id))
    return hits
