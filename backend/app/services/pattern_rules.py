"""Text rules for dark patterns the trained classifier has no label for."""

from __future__ import annotations

import re

_I = re.IGNORECASE

RULES: dict[str, list[re.Pattern]] = {
    "confirmshaming": [
        re.compile(
            r"\bno,?\s+(?:thanks|thank you)[,.!]?\s+i(?:'d| would)?\s*(?:\w+\s+)?"
            r"(?:don['’]?t|do not|hate|prefer|rather|like)\b", _I),
        re.compile(
            r"\bi(?:['’]ll| will| don['’]?t| do not)\s+(?:want|need|like|care)?\s*(?:to\s+)?"
            r"(?:save money|saving money|protect myself|protection|miss out|pay full price|pay more)\b", _I),
    ],
    "forced_arbitration": [
        re.compile(r"\b(?:binding|mandatory|final and binding)\s+(?:individual\s+)?arbitration\b", _I),
        re.compile(r"\bwaive\w*\b[^.]{0,80}\b(?:class[- ]action|jury trial|right to sue|right to a jury)", _I),
    ],
    "unilateral_changes": [
        re.compile(
            r"\b(?:may|can|reserves?\s+the\s+right\s+to)\s+(?:change|modify|amend|revise|alter|update|increase)\b"
            r"[^.]{0,120}\b(?:without\s+(?:prior\s+|any\s+)?notice|at\s+any\s+time|sole\s+discretion)", _I),
    ],
    "third_party_sharing": [
        re.compile(
            r"\b(?:share|sell|disclose|transfer)\b[^.]{0,80}\b(?:data|information|details)\b"
            r"[^.]{0,80}\b(?:third[- ]part(?:y|ies)|affiliates|marketing partners|advertisers)\b", _I),
    ],
}

_NEGATED_SHARING = re.compile(
    r"\b(?:not|never|don['’]?t|won['’]?t)\s+(?:\w+\s+)?(?:share|sell|disclose|transfer)\b", _I)
_CONFIDENCE = 0.8


def rule_evidence(label: str, sentence: str) -> list[str]:
    """Return the wording that triggered a rule-based label.

    Args:
        label: One of the RULES labels.
        sentence: Clause text.

    Returns:
        The matched phrases.
    """
    return [m.group().strip() for p in RULES[label] if (m := p.search(sentence))]


def match_rules(sentence: str) -> dict[str, float]:
    """Return the rule-based labels that apply to a clause.

    Args:
        sentence: Clause text.

    Returns:
        Dict mapping matched label to a fixed confidence.
    """
    found = {
        label: _CONFIDENCE
        for label, patterns in RULES.items()
        if any(p.search(sentence) for p in patterns)
    }
    if "third_party_sharing" in found and _NEGATED_SHARING.search(sentence):
        del found["third_party_sharing"]
    return found
