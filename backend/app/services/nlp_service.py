"""NLP service: Legal-BERT multi-label classifier for T&C dark patterns."""

from __future__ import annotations

import os
import re
import threading
from typing import List

import structlog

from app.config import get_settings
from app.models.scan import LabeledClause, NLPLabel
from app.services.pattern_evidence import find_evidence
from app.services.pattern_rules import RULES, match_rules, rule_evidence

logger = structlog.get_logger(__name__)

# ── Label metadata ────────────────────────────────────────────────────────────

_LABEL_EXPLANATIONS: dict[str, str] = {
    "fee_burial": "Hidden fees are buried in long paragraphs to avoid attention.",
    "auto_renewal_trap": "Subscription auto-renews without clear notice, making cancellation difficult.",
    "urgency_language": "Artificial urgency or scarcity pressure is used to rush the decision.",
    "ambiguous_opt_out": "Saying no is made hard, or you are taken to agree without being asked.",
    "misleading_free": "'Free' offer hides required purchases or automatic charges.",
    "confirmshaming": "The wording tries to make you feel guilty for saying no.",
    "forced_arbitration": "You give up the right to sue or join a class action.",
    "unilateral_changes": "The company can change the terms or price without asking you.",
    "third_party_sharing": "Your personal data can be passed to other companies.",
    "clean": "No dark patterns detected in this clause.",
}

_LABEL_RECOMMENDATIONS: dict[str, str] = {
    "fee_burial": "Ask for the total cost in writing, with every fee included.",
    "auto_renewal_trap": "Set a reminder before the renewal date and check how to cancel first.",
    "urgency_language": "Take your time. Reload the page later to see whether the offer really ends.",
    "ambiguous_opt_out": "Look for the privacy settings and confirm in writing that you opted out.",
    "misleading_free": "Check when billing starts and whether a card is needed for the free offer.",
    "confirmshaming": "Ignore the tone and pick the option that suits you.",
    "forced_arbitration": "Check whether you can opt out of arbitration, often within 30 days.",
    "unilateral_changes": "Save a copy of the terms today so you can prove what you agreed to.",
    "third_party_sharing": "Opt out of data sharing in the privacy settings where you can.",
}

_LABEL_SEVERITY: dict[str, float] = {
    "fee_burial": 0.9,
    "auto_renewal_trap": 0.85,
    "urgency_language": 0.6,
    "ambiguous_opt_out": 0.75,
    "misleading_free": 0.8,
    "confirmshaming": 0.5,
    "forced_arbitration": 0.8,
    "unilateral_changes": 0.75,
    "third_party_sharing": 0.7,
    "clean": 0.0,
}

# Output order of the trained model. Rule-only labels are not model outputs.
_LABELS = [lbl.value for lbl in NLPLabel if lbl.value not in RULES]
_THRESHOLD = 0.5  # sigmoid threshold for multi-label
_BATCH_SIZE = 16
_MAX_CLAUSES = 500
_MAX_CLAUSE_CHARS = 2000


class NLPPredictor:
    """Legal-BERT multi-label classifier.

    Falls back to a heuristic mock classifier when model weights are absent.
    """

    def __init__(self) -> None:
        """Initialize the predictor (weights loaded lazily)."""
        self._model = None
        self._tokenizer = None
        self._loaded = False
        self._lock = threading.Lock()

    def _try_load(self) -> bool:
        """Attempt to load model weights. Returns True if successful."""
        if self._loaded:
            return True
        settings = get_settings()
        model_path = settings.nlp_model_path

        if not os.path.exists(model_path):
            logger.warning("NLP model weights not found — using mock classifier", path=model_path)
            return False

        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer

            self._tokenizer = AutoTokenizer.from_pretrained(model_path)
            self._model = AutoModelForSequenceClassification.from_pretrained(model_path)
            self._model.eval()
            self._loaded = True
            logger.info("NLP model loaded", path=model_path)
            return True
        except Exception as exc:
            logger.error("Failed to load NLP model", error=str(exc))
            return False

    def _mock_predict(self, sentence: str) -> dict[str, float]:
        """Heuristic keyword-based mock classifier for development.

        Args:
            sentence: Input clause text.

        Returns:
            Dict mapping label → confidence score.
        """
        text_lower = sentence.lower()
        scores: dict[str, float] = {}

        keyword_map = {
            "fee_burial": ["fee", "charge", "cost", "payment", "rate", "apr", "interest"],
            "auto_renewal_trap": ["auto-renew", "automatically renew", "cancel within", "recurring"],
            "urgency_language": ["limited time", "act now", "expires", "hurry", "today only"],
            "ambiguous_opt_out": ["opt out", "unsubscribe", "unless you", "by default"],
            "misleading_free": ["free", "no cost", "complimentary", "zero cost"],
        }

        for label, keywords in keyword_map.items():
            matches = sum(1 for kw in keywords if kw in text_lower)
            scores[label] = min(0.95, matches * 0.3) if matches else 0.05

        # If no strong signals, label as clean
        max_score = max(scores.values()) if scores else 0.0
        scores["clean"] = 0.9 if max_score < 0.3 else 0.1
        return scores

    def _real_predict(self, sentences: List[str]) -> List[dict[str, float]]:
        """Run Legal-BERT inference on a batch of sentences.

        Args:
            sentences: Clause texts.

        Returns:
            One dict per sentence mapping label → sigmoid confidence score.
        """
        import torch

        results: List[dict[str, float]] = []
        for start in range(0, len(sentences), _BATCH_SIZE):
            inputs = self._tokenizer(
                sentences[start:start + _BATCH_SIZE],
                return_tensors="pt",
                max_length=512,
                truncation=True,
                padding=True,
            )
            with torch.no_grad():
                logits = self._model(**inputs).logits
            results.extend(dict(zip(_LABELS, row)) for row in torch.sigmoid(logits).tolist())
        return results

    def classify_clauses(self, text: str) -> List[LabeledClause]:
        """Split text into sentences and classify each clause.

        Args:
            text: Full T&C document text.

        Returns:
            List of LabeledClause objects with detected patterns.
        """
        # Pages repeat text in nested elements, so classify each distinct clause once.
        sentences = list(dict.fromkeys(
            s[:_MAX_CLAUSE_CHARS] for s in _split_sentences(text) if len(s) >= 20
        ))
        if len(sentences) > _MAX_CLAUSES:
            logger.warning("Clause limit reached", total=len(sentences), analysed=_MAX_CLAUSES)
            sentences = sentences[:_MAX_CLAUSES]
        if not sentences:
            return []

        with self._lock:
            use_real = self._try_load()
        predictions = (
            self._real_predict(sentences) if use_real else [self._mock_predict(s) for s in sentences]
        )
        return [_label_clause(s, scores) for s, scores in zip(sentences, predictions)]


def _label_clause(sentence: str, scores: dict[str, float]) -> LabeledClause:
    """Combine model scores and text rules into one labeled clause.

    Args:
        sentence: Clause text.
        scores: Label → confidence from the classifier.

    Returns:
        The LabeledClause, with its most severe label first.
    """
    scores = {**scores, **match_rules(sentence)}
    evidence = {
        lbl: rule_evidence(lbl, sentence) if lbl in RULES else find_evidence(lbl, sentence)
        for lbl, score in scores.items()
        if score >= _THRESHOLD and lbl != "clean"
    }

    def severity_of(label: str) -> float:
        """Weight a label's confidence by how harmful the pattern is."""
        return _LABEL_SEVERITY.get(label, 0.0) * scores.get(label, 0.0)

    # A label without supporting words is a guess of the classifier, so it is dropped.
    # "clean" cannot hold for a clause that also shows a pattern.
    detected = sorted(
        (lbl for lbl, phrases in evidence.items() if phrases), key=severity_of, reverse=True
    ) or ["clean"]
    primary = detected[0]

    return LabeledClause(
        text=sentence,
        labels=[NLPLabel(lbl) for lbl in detected],
        confidences={lbl: round(score, 4) for lbl, score in scores.items()},
        severity=round(severity_of(primary), 4),
        explanation=_LABEL_EXPLANATIONS.get(primary, ""),
        recommendation=_LABEL_RECOMMENDATIONS.get(primary),
        evidence=evidence.get(primary, []),
    )


def _split_sentences(text: str) -> List[str]:
    """Split text into sentences on period/newline boundaries.

    Args:
        text: Raw input text.

    Returns:
        List of sentence strings.
    """
    # Split on sentence-ending punctuation followed by whitespace or newlines
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [s.strip() for s in sentences if s.strip()]


# ── Module-level singleton ────────────────────────────────────────────────────

_predictor: NLPPredictor | None = None


def get_nlp_predictor() -> NLPPredictor:
    """Return the module-level NLPPredictor singleton."""
    global _predictor
    if _predictor is None:
        _predictor = NLPPredictor()
    return _predictor
