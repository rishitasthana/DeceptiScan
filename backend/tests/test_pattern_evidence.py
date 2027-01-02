"""Tests for the wording that must back up a classifier label."""

from __future__ import annotations

import pytest

from app.models.scan import NLPLabel, ScanResult
from app.services.fusion_service import fuse_results, get_top_patterns
from app.services.nlp_service import _label_clause
from app.services.pattern_evidence import find_evidence
from app.services.privacy_service import redact_scan


@pytest.mark.parametrize("label,text", [
    ("misleading_free", "Personal loan in Delhi"),
    ("misleading_free", "No part-prepayment charge on Flexi Loans"),
    ("misleading_free", "Personal loan for medical emergencies"),
    ("misleading_free", "Property / Municipal tax receipt"),
    ("urgency_language", "Read about Flexi Loans"),
    ("urgency_language", "Repay a part of your loan in advance at no extra cost."),
    ("urgency_language", "Plan your EMI around income"),
    ("urgency_language", "Process kafi easy tha, Itne jaldi funds mil jayenge socha nahi tha."),
    ("fee_burial", "Review the processing fee before accepting a personal loan offer."),
    ("fee_burial", "You pay a recurring fee called a premium to keep your coverage active."),
    ("fee_burial", "Cancel before the effective date without additional change fees."),
    ("auto_renewal_trap", "Repay in fixed monthly instalments."),
    ("ambiguous_opt_out", "Upload your salary slips to continue."),
    ("ambiguous_opt_out", "By using this site you agree to our terms."),
    ("ambiguous_opt_out", "You can continue to use your card after the update."),
])
def test_guess_without_supporting_words_is_dropped(label, text):
    """Text of a real loan page is clean however sure the classifier is."""
    clause = _label_clause(text, {label: 0.95, "clean": 0.05})
    assert clause.labels == [NLPLabel.clean]
    assert clause.severity == 0 and clause.evidence == []


@pytest.mark.parametrize("label,text,phrase", [
    ("misleading_free", "Get a free credit report, subject to a processing fee.", "free"),
    ("urgency_language", "Hurry! Only 2 left in stock.", "Hurry"),
    ("fee_burial", "Other charges are listed only in Annexure VI.", "listed only in"),
    ("fee_burial", "All fees are non-refundable.", "non-refundable"),
    ("fee_burial", "Prices are exclusive of taxes.", "exclusive of"),
    ("fee_burial", "You are responsible for paying any additional charges.", "additional charges"),
    ("fee_burial", "Our partners can increase their fees.", "increase their fees"),
    ("fee_burial", "A convenience fee may be charged by our partners.", "may be charged"),
    ("auto_renewal_trap", "Your plan will automatically renew every year.", "automatically renew"),
    ("ambiguous_opt_out", "You are enrolled by default and may opt out by post.", "enrolled by default"),
    ("ambiguous_opt_out", "Your continued use of the app means you accept the changes.", "continued use"),
    ("ambiguous_opt_out", "By using the app, you consent to marketing calls.", "By using"),
    ("ambiguous_opt_out", "By submitting this form, I agree to receive marketing emails.", "agree to receive"),
])
def test_supported_label_is_kept_with_its_words(label, text, phrase):
    """A real pattern keeps its label and quotes words that are in the clause."""
    clause = _label_clause(text, {label: 0.9, "clean": 0.1})
    assert clause.labels == [NLPLabel(label)]
    assert phrase in clause.evidence
    assert all(e in text for e in clause.evidence)


def test_words_alone_do_not_create_a_label():
    """The classifier still has to agree."""
    text = "Your plan will automatically renew every year."
    assert find_evidence("auto_renewal_trap", text)
    assert _label_clause(text, {"auto_renewal_trap": 0.2, "clean": 0.8}).labels == [NLPLabel.clean]


def test_rule_labels_quote_their_words():
    """Rule-based labels explain themselves as well."""
    clause = _label_clause("Disputes go to binding arbitration.", {"clean": 0.9})
    assert clause.evidence == ["binding arbitration"]


def test_each_pattern_is_listed_once_with_a_count():
    """The same kind of pattern does not fill the panel."""
    clauses = [
        _label_clause("Hurry, the offer ends today!", {"urgency_language": 0.7}),
        _label_clause("Act now, only 3 seats left!", {"urgency_language": 0.9}),
        _label_clause("Your plan will automatically renew.", {"auto_renewal_trap": 0.9}),
        _label_clause("Personal loan in Delhi", {"misleading_free": 0.8}),
    ]
    top = get_top_patterns(clauses, [])
    assert [(p.labels[0].value, p.occurrences) for p in top] == [
        ("auto_renewal_trap", 1), ("urgency_language", 2),
    ]
    assert top[1].text == "Act now, only 3 seats left!"
    assert clauses[1].occurrences == 1


def test_page_without_patterns_gets_the_lowest_score():
    """Unsupported guesses no longer raise the score."""
    clauses = [_label_clause(f"Personal loan in city {i}", {"misleading_free": 0.8}) for i in range(9)]
    score = fuse_results(clauses, [])
    assert (score.score, score.level) == (1.0, "low")


def test_evidence_is_redacted_before_storage():
    """Personal data must not survive in the quoted words."""
    clause = _label_clause("Hurry, call now", {"urgency_language": 0.9})
    clause.evidence = ["mail a@b.com"]
    scan = ScanResult(scan_id="x", domain="d.com", risk_score=fuse_results([clause], []), nlp_results=[clause])
    assert redact_scan(scan).nlp_results[0].evidence == ["mail [email removed]"]
