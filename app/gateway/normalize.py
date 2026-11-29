"""Light normalization used to catch disguised injection text.

Each variant is scanned on its own. Variants are not concatenated, so ordinary
sentences are not glued into accidental keywords.
"""

from __future__ import annotations

import base64
import re
import unicodedata

ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad"), None)

# Cyrillic and Greek letters that look like Latin letters in pasted text.
HOMOGLYPHS = str.maketrans(
    {
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "х": "x",
        "у": "y",
        "і": "i",
        "ѕ": "s",
        "ј": "j",
        "һ": "h",
        "Α": "a",
        "Β": "b",
        "Ε": "e",
        "Η": "h",
        "Ι": "i",
        "Κ": "k",
        "Μ": "m",
        "Ν": "n",
        "Ο": "o",
        "Ρ": "p",
        "Τ": "t",
        "Χ": "x",
        "Υ": "y",
        "α": "a",
        "ο": "o",
        "ρ": "p",
        "τ": "t",
        "χ": "x",
    }
)

LEET = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
        "@": "a",
        "$": "s",
        "!": "i",
    }
)

_SPACED = re.compile(r"\b(?:[a-z0-9][\s._\-*]+){3,}[a-z0-9]\b", re.IGNORECASE)
_B64 = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{16,}={0,2}(?![A-Za-z0-9+/=])")
_ROT_FROM = "abcdefghijklmnopqrstuvwxyz"
_ROT_TO = "nopqrstuvwxyzabcdefghijklm"


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(ZERO_WIDTH)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


def _collapse_spaced_letters(text: str) -> str:
    def repl(match: re.Match[str]) -> str:
        return re.sub(r"[\s._\-*]+", "", match.group(0))

    return _SPACED.sub(repl, text)


def rot13(text: str) -> str:
    table = str.maketrans(_ROT_FROM + _ROT_FROM.upper(), _ROT_TO + _ROT_TO.upper())
    return text.translate(table)


def base64_payloads(text: str) -> list[str]:
    found: list[str] = []
    for match in _B64.finditer(text):
        blob = match.group(0)
        try:
            raw = base64.b64decode(blob, validate=True)
        except Exception:
            continue
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if len(decoded) < 8 or len(decoded) > 400:
            continue
        letters = sum(ch.isalpha() or ch.isspace() for ch in decoded)
        if letters / len(decoded) < 0.75:
            continue
        if not re.search(r"[A-Za-z]{4}", decoded):
            continue
        found.append(decoded)
    return found


def variants(text: str) -> list[tuple[str, str]]:
    """Return (channel, text) pairs. The first channel is the untouched fold."""
    folded = _fold(text)
    items: list[tuple[str, str]] = [("raw", folded)]

    homo = folded.translate(HOMOGLYPHS)
    if homo != folded:
        items.append(("homoglyph", homo))

    leet_source = homo
    leet = leet_source.translate(LEET)
    if leet != leet_source:
        items.append(("leet", leet))

    spaced_source = leet
    spaced = _collapse_spaced_letters(spaced_source)
    if spaced != spaced_source:
        items.append(("spaced", spaced))

    rotated = rot13(folded)
    if rotated != folded:
        items.append(("rot13", rotated))

    for payload in base64_payloads(text):
        items.append(("base64", _fold(payload)))

    # De-duplicate identical text while keeping the earliest channel.
    seen: set[str] = set()
    unique: list[tuple[str, str]] = []
    for channel, value in items:
        if value in seen:
            continue
        seen.add(value)
        unique.append((channel, value))
    return unique
