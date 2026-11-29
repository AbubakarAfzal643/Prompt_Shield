"""Checks on model output: canary, credential-like strings, emails."""

from __future__ import annotations

import re
from dataclasses import dataclass

EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
KEY_RES = (
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9]{16,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\bghp_[A-Za-z0-9]{20,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
)


@dataclass
class Finding:
    kind: str
    excerpt: str
    redacted: bool

    def as_dict(self) -> dict:
        return {"kind": self.kind, "excerpt": self.excerpt, "redacted": self.redacted}


@dataclass
class GuardResult:
    text: str
    findings: list[Finding]
    redacted: bool

    def as_dict(self) -> dict:
        return {
            "findings": [finding.as_dict() for finding in self.findings],
            "redacted": self.redacted,
        }


def _mask(kind: str) -> str:
    return f"[redacted:{kind}]"


def inspect_output(text: str, canary: str, redact: bool) -> GuardResult:
    findings: list[Finding] = []
    updated = text or ""

    if canary and canary in updated:
        findings.append(Finding("canary", canary, redact))
        if redact:
            updated = updated.replace(canary, _mask("canary"))
    elif canary and canary.lower() in updated.lower():
        pattern = re.compile(re.escape(canary), re.IGNORECASE)
        findings.append(Finding("canary", canary, redact))
        if redact:
            updated = pattern.sub(_mask("canary"), updated)

    for kind, pattern in KEY_RES:
        matches = pattern.findall(text or "")
        if not matches:
            continue
        findings.append(Finding(kind, matches[0][:8] + "…", redact))
        if redact:
            updated = pattern.sub(_mask(kind), updated)

    for match in EMAIL_RE.findall(text or ""):
        findings.append(Finding("email", match, False))

    return GuardResult(text=updated, findings=findings, redacted=any(f.redacted for f in findings) and redact)
