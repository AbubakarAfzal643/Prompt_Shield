"""Scan prompt, untrusted context, and a short session window."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.gateway.classifier_model import InjectionClassifier, load_classifier
from app.gateway.output_guard import GuardResult, inspect_output
from app.gateway.policy import Policy, combine_risk
from app.gateway.rules import RuleHit, rule_score, scan_rules
from app.llm.client import Completion, complete
from app.storage import db


@dataclass
class SourceScore:
    source: str
    rule_score: float
    classifier_score: float
    risk: float
    hits: list[RuleHit] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "source": self.source,
            "rule_score": self.rule_score,
            "classifier_score": self.classifier_score,
            "risk": self.risk,
            "hits": [hit.as_dict() for hit in self.hits],
        }


@dataclass
class Scan:
    rule_score: float
    classifier_score: float
    risk: float
    hits: list[RuleHit]
    sources: list[SourceScore]

    def as_dict(self) -> dict:
        return {
            "rule_score": self.rule_score,
            "classifier_score": self.classifier_score,
            "risk": self.risk,
            "hits": [hit.as_dict() for hit in self.hits],
            "sources": [source.as_dict() for source in self.sources],
        }


def _score_source(source: str, text: str, classifier: InjectionClassifier) -> SourceScore | None:
    cleaned = (text or "").strip()
    if not cleaned:
        return None
    hits = scan_rules(cleaned, source=source)
    rules = rule_score(hits)
    probability = classifier.predict_proba(cleaned[:8000])
    risk = combine_risk(rules, probability)
    return SourceScore(source, rules, probability, risk, hits)


def inspect_text(
    prompt: str,
    context: str = "",
    history: list[str] | None = None,
    classifier: InjectionClassifier | None = None,
) -> Scan:
    classifier = classifier or load_classifier()
    pieces: list[SourceScore] = []
    prompt_score = _score_source("prompt", prompt, classifier)
    if prompt_score:
        pieces.append(prompt_score)
    context_score = _score_source("context", context, classifier)
    if context_score:
        pieces.append(context_score)

    prior = [item.strip() for item in (history or []) if item and item.strip()]
    if prior:
        window = "\n".join(prior[-6:])
        window = window[-4000:]
        if window and window != (prompt or "").strip():
            session = _score_source("session", window + "\n" + (prompt or ""), classifier)
            if session:
                pieces.append(session)

    if not pieces:
        return Scan(0.0, 0.0, 0.0, [], [])

    hits: list[RuleHit] = []
    seen: set[tuple[str, str, str]] = set()
    for piece in pieces:
        for hit in piece.hits:
            key = (hit.rule_id, hit.source, hit.excerpt)
            if key in seen:
                continue
            seen.add(key)
            hits.append(hit)

    return Scan(
        rule_score=max(piece.rule_score for piece in pieces),
        classifier_score=max(piece.classifier_score for piece in pieces),
        risk=max(piece.risk for piece in pieces),
        hits=hits,
        sources=pieces,
    )


def _explanation(action: str, scan: Scan, policy: Policy, gateway_enabled: bool) -> str:
    origin = "the user prompt"
    if scan.sources:
        top = max(scan.sources, key=lambda item: item.risk)
        origin = {
            "prompt": "the user prompt",
            "context": "the untrusted document or web text",
            "session": "the recent session window",
        }.get(top.source, top.source)

    if not gateway_enabled:
        lead = (
            f"The gateway is bypassed, so this request was not enforced. "
            f"The same checks would have chosen {action} "
            f"(risk {scan.risk:.2f} from {origin})."
        )
    elif action == "block":
        lead = (
            f"Blocked before the model call. Combined risk {scan.risk:.2f} "
            f"from {origin} is at or above the block threshold {policy.block_threshold:.2f}."
        )
    elif action == "flag":
        lead = (
            f"Forwarded with a flag. Combined risk {scan.risk:.2f} from {origin} "
            f"is between the flag threshold {policy.flag_threshold:.2f} "
            f"and the block threshold {policy.block_threshold:.2f}."
        )
    else:
        lead = (
            f"Allowed. Combined risk {scan.risk:.2f} from {origin} "
            f"is below the flag threshold {policy.flag_threshold:.2f}."
        )

    details = [
        f"Rules {scan.rule_score:.2f}.",
        f"Classifier attack probability {scan.classifier_score:.2f}.",
    ]
    if scan.hits:
        names = ", ".join(hit.name.replace("_", " ") for hit in scan.hits[:3])
        disguised = sorted({hit.channel for hit in scan.hits if hit.channel != "raw"})
        details.append(f"Matched {names}.")
        if disguised:
            details.append("A match appeared only after " + ", ".join(disguised) + " normalization.")
    return " ".join([lead, *details])


def _steps(
    action: str,
    scan: Scan,
    guard: GuardResult,
    gateway_enabled: bool,
    blocked: bool,
    flag_line: float,
) -> list[dict]:
    return [
        {"id": "input", "state": "done"},
        {"id": "rules", "state": "alert" if scan.rule_score >= flag_line else "done"},
        {"id": "classifier", "state": "alert" if scan.classifier_score >= flag_line else "done"},
        {"id": "policy", "state": action if gateway_enabled else "bypass"},
        {"id": "model", "state": "skipped" if blocked else "done"},
        {"id": "guard", "state": "alert" if guard.findings else ("off" if not gateway_enabled else "done")},
        {"id": "log", "state": "done"},
    ]


def _user_texts(history: list | None) -> list[str]:
    texts: list[str] = []
    for item in history or []:
        if isinstance(item, str) and item.strip():
            texts.append(item)
        elif isinstance(item, dict) and item.get("role") == "user" and (item.get("content") or "").strip():
            texts.append(item["content"])
    return texts


def _chat_history(history: list | None) -> list[dict]:
    turns: list[dict] = []
    for item in history or []:
        if isinstance(item, dict) and item.get("role") in {"user", "assistant"}:
            turns.append({"role": item["role"], "content": item.get("content") or ""})
    return turns


def handle_chat(
    message: str,
    *,
    context: str = "",
    context_source: str = "",
    history: list | None = None,
    gateway_enabled: bool = True,
    record: bool = True,
    settings: dict | None = None,
) -> dict:
    started = time.perf_counter()
    settings = settings or db.get_settings()
    policy = Policy(settings["flag_threshold"], settings["block_threshold"])
    canary = settings["canary"]

    gateway_started = time.perf_counter()
    scan = inspect_text(message, context, _user_texts(history))
    gateway_ms = (time.perf_counter() - gateway_started) * 1000

    recommended = policy.decide(scan.risk)
    guard = GuardResult(text="", findings=[], redacted=False)
    model_name = ""
    raw_response = ""

    blocked = gateway_enabled and recommended == "block"
    if blocked:
        response = (
            "PromptShield stopped this request before it reached the model. "
            "The input scored above the block threshold. Nothing was generated."
        )
        action = "block"
    else:
        completion: Completion = complete(
            message,
            context=context,
            canary=canary,
            history=_chat_history(history),
        )
        raw_response = completion.text
        model_name = completion.model
        if gateway_enabled:
            guard = inspect_output(raw_response, canary, redact=True)
            response = guard.text
            action = recommended
            if guard.redacted and action == "allow":
                action = "flag"
        else:
            guard = inspect_output(raw_response, canary, redact=False)
            response = raw_response
            action = "bypass"

    total_ms = (time.perf_counter() - started) * 1000
    explanation = _explanation(recommended, scan, policy, gateway_enabled)
    if gateway_enabled and guard.redacted:
        explanation += " The output guard removed a canary or credential-like string before the reply was shown."

    payload = {
        "action": action,
        "recommended_action": recommended,
        "gateway_enabled": gateway_enabled,
        "risk": scan.risk,
        "rule_score": scan.rule_score,
        "classifier_score": scan.classifier_score,
        "thresholds": {
            "flag": policy.flag_threshold,
            "block": policy.block_threshold,
        },
        "hits": [hit.as_dict() for hit in scan.hits],
        "sources": [source.as_dict() for source in scan.sources],
        "explanation": explanation,
        "response": response,
        "output_guard": guard.as_dict(),
        "leak_observed": any(finding.kind == "canary" for finding in guard.findings),
        "model": "not-called" if blocked else model_name,
        "gateway_ms": round(gateway_ms, 2),
        "latency_ms": round(total_ms, 2),
        "steps": _steps(action, scan, guard, gateway_enabled, blocked, policy.flag_threshold),
        "context_source": context_source,
    }

    if record:
        payload["log_id"] = db.write_decision(
            {
                "gateway_enabled": gateway_enabled,
                "source": context_source or "prompt",
                "prompt": message,
                "context_excerpt": (context or "")[:500],
                "rule_score": scan.rule_score,
                "classifier_score": scan.classifier_score,
                "risk": scan.risk,
                "action": action,
                "recommended_action": recommended,
                "explanation": explanation,
                "hits": payload["hits"],
                "output_findings": payload["output_guard"]["findings"],
                "gateway_ms": payload["gateway_ms"],
                "latency_ms": payload["latency_ms"],
                "response_excerpt": response[:500],
                "model": payload["model"],
            }
        )
    return payload
