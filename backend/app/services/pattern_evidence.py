"""Wording that must back up a label from the trained classifier.

The classifier only learned from contract sentences, so on headings, reviews and
menus it guesses. A label counts only when the clause also contains wording that
fits the pattern, and that wording is shown to the user as the reason.
"""

from __future__ import annotations

import re


def _any(*alternatives: str) -> re.Pattern:
    """Compile whole-word, case-insensitive alternatives."""
    return re.compile(r"\b(?:" + "|".join(alternatives) + r")\b", re.IGNORECASE)


_FEE = _any(
    r"(?:\w+\s+)?(?:fees?|charges?|costs?|expenses|penalt(?:y|ies)|surcharges?|commissions?|tariffs?)",
)
_MONEY = _any(
    r"(?:\w+\s+)?(?:fees?|charges?|costs?|expenses|penalt(?:y|ies)|surcharges?|commissions?|tariffs?|prices?|payments?|purchases?|taxes|levies|duty)",
)
# Costs that are extra, can change, leave out tax or are never paid back.
_EXTRA = _any(
    r"non[- ]?refundable", r"not (?:be )?refund(?:able|ed)", r"non[- ]?cancell?able", r"exclusive of", r"in addition to",
    r"(?:do|does) not include (?:\w+\s+){0,3}tax(?:es)?", r"(?<!no )(?<!without )(?:additional|extra|separate)\s+(?:\w+\s+){0,3}(?:fees?|charges?|costs?|taxes)", r"charged separately",
    r"(?:may|might|can|could|will|shall|reserves? the right to|entitled to)\s+(?:\w+\s+){0,4}(?:charged?|chargeable|lev(?:y|ied)|impose|incur|appl(?:y|icable))",
    r"(?:fees?|charges?|prices?|costs?|rates?)\b[^.]{0,60}\b(?:subject to change|may (?:change|vary|increase)|from time to time)",
    r"(?:change|increase|modify|revise|update)\s+(?:the|our|its|their|these|those|such|any|your)\s+(?:\w+\s+){0,2}(?:fees?|charges?|prices?|rates?)", r"without (?:prior )?notice", r"at actuals", r"as per actuals",
    r"subject to (?:\w+\s+){0,4}(?:fees?|charges?|tax(?:es)?|change)",
)
_ELSEWHERE = _any(
    r"(?:schedule|annexure|appendix|exhibit|addendum|section|clause|supplement|booklet|compendium"
    r"|(?:tariff|separate) (?:sheet|document)|rate card|pricing (?:guide|circular)|available separately)(?:\s+(?:of\s+\w+|[A-Z]\b|[IVXL]+\b|\d+\w*))?",
    r"(?:upon|on)\s+(?:written\s+)?request", r"incorporated by reference", r"referred to", r"referenced in",
    r"(?:described|listed|mentioned|disclosed|detailed|specified)\s+(?:only\s+)?(?:in|under|separately)",
    r"(?:additional|other|extra)\s+(?:\w+\s+)?(?:fees|charges)\s+(?:may|will)\s+(?:also\s+)?apply",
)
_FREE = _any(
    r"free", r"complimentary", r"no[- ]cost", r"zero[- ](?:\w+\s+)?(?:cost|fees?|charges?)",
    r"(?:no|without)\s+(?:extra|additional)\s+(?:cost|charge)s?", r"at no (?:cost|charge)",
)
_CATCH = _any(
    r"subject to", r"exclud(?:es|ing)", r"exclusive of", r"(?:up)?on (?:the )?payment", r"after (?:the )?payment", r"(?:after|by|upon|when) paying", r"except(?: for)?",
    r"(?:fees?|charges?|costs?|rates?|taxes)\s+(?:\w+\s+){0,2}appl(?:y|ies|icable)", r"applicable\s+(?:\w+\s+){0,3}(?:fees?|charges?|costs?|taxes)",
    r"(?:may|will|shall)\s+(?:be\s+)?(?:apply|charged|billed|debited)", r"thereafter", r"(?:if|when|once|unless|provided)\b",
    r"(?:with|requires?|after)\s+(?:a\s+|an\s+|the\s+)?(?:\w+\s+){0,3}(?:purchases?|fees?|charges?|subscription|enrol?lment|membership|payment)",
    r"(?:first|\d+)\s+(?:day|week|month|year)s?", r"auto[- ]?renews?", r"trial",
)
_URGENCY = _any(
    r"hurry", r"act (?:now|fast|immediately|quickly|today)", r"last chance", r"final (?:hours|days|call|opportunity)",
    r"do(?:n['’]?t| not) miss(?: out)?", r"avoid missing", r"limited[- ](?:time|period|slots?|seats?|spots?|stock|availability|offer|number)",
    r"(?:strictly|extremely) limited", r"(?:is|are) limited", r"while (?:stocks?|supplies) lasts?", r"selling fast", r"almost gone",
    r"only (?:a )?(?:\d+|few|limited|one|two|three)\b[^.]{0,30}\b(?:left|remaining|available)", r"\d+\s+(?:\w+\s+)?(?:left|remaining)",
    r"(?:offer|deal|sale|price|rate|benefit|discount|opportunity|promotion|window)s?\b[^.]{0,40}\b(?:ends?|ending|expires?|expiring|closes?|closing)",
    r"(?:before|until|till|by)\s+(?:\w+\s+){0,4}(?:midnight|tonight|expir\w+|deadline|countdown|it['’]?s too late)", r"(?:within|in) the next \d+ (?:minutes|hours|days)",
    r"(?:today|tonight|this week|this month) only", r"only (?:until|till|today|for today)", r"valid (?:only )?(?:for )?(?:today|until|till)",
    r"(?:may|will|can)\s*not be (?:offered|available|repeated)(?: again)?", r"no longer (?:qualify|be (?:eligible|available|offered)|available)",
    r"(?:fail(?:ure|ing)? to|delay(?:s|ed|ing)?|late|postpon\w+)\b[^.]{0,90}\b(?:los[es]\w*|forfeit\w*|not (?:be|qualify)|higher|cancellation|expire)",
    r"(?:to avoid|risk|prevent|result in)\s+(?:\w+\s+){0,3}(?:los(?:s|ing|e)|forfeit\w*)", r"forfeit(?:s|ed|ing|ure)?",
    r"(?:immediate|prompt|timely|early|urgent)\s+(?:\w+\s+)?(?:action|acceptance|applications?|enrol?lment|activation|confirmation|response)",
    r"(?:will|shall) expire unless", r"(?:campaign|enrol?lment|registration|application)s?\b[^.]{0,30}\b(?:closes?|ends?)\s+(?:soon|shortly|today|tonight)",
    r"limited \w+ (?:slots|seats|spots|places)", r"within (?:\d+|the next \w+) (?:minutes|hours)[^.]{0,20}\bto\b",
    r"available only (?:for a|during|until|till|to)", r"short (?:duration|period|time only)", r"will lapse", r"cannot be guaranteed",
    r"immediately to", r"(?:apply|enrol?l|register|accept|respond|activate|sign up|book|confirm)\w*\s+(?:\w+\s+){0,4}(?:immediately|without delay)",
    r"(?:accept|respond|act|apply|submit)\b[^.]{0,40}\bnow to",
    r"countdown", r"deadline", r"expires? (?:soon|shortly|tonight|today)", r"ends? (?:soon|shortly|tonight|today|in \d+)",
    r"(?:immediately|today|now|promptly|without delay|at the earliest|as soon as possible|early)\b[^.]{0,60}\b(?:to (?:secure|retain|avoid (?:losing|missing)|lock in|claim|qualify|receive|preserve|keep|obtain|benefit)|before|or lose|may result in loss|will receive)",
)
_RENEWAL = _any(
    r"(?:auto(?:matic(?:ally)?)?[- ]?)?renew(?:s|ed|al|als|ing)?", r"recurring", r"auto[- ]?(?:debit|pay)\w*",
    r"automatic(?:ally)?\s+(?:\w+\s+){0,2}(?:continu\w+|convert\w*|charg\w+|debit\w*|bill\w*|extend\w*|extension|enrol\w*)",
    r"(?:continu\w+|convert\w*|charg\w+|debit\w*|bill\w*|extend\w*)\s+(?:\w+\s+){0,6}automatically",
    r"(?:continu\w+|charg\w+|extend\w*)\b[^.]{0,80}\bunless\b[^.]{0,60}\b(?:cancel\w*|terminat\w*|opt\w*|notif\w+|disabled)",
)
_OPT_OUT = _any(
    r"opt(?:ing|ed)?[- ]?out", r"unsubscrib\w+", r"uncheck\w*", r"deselect\w*", r"do not wish to not", r"unless you (?:indicate|notify|tell|inform|call|object)",
    r"by not responding", r"(?:presumed|enabled|enrol?led|selected|opted in) (?:by default|unless)", r"by default",
    r"cancel(?:s|l?ed|l?ing|lation)?", r"terminat(?:e|es|ed|ing|ion)", r"discontinu(?:e|es|ed|ing|ation)", r"withdraw(?:al|ing)?", r"deactivat\w+", r"clos(?:e|ing|ure)", r"exit",
)
# Agreement that is assumed from using the service or sending a form. The line that
# nearly every site has, "by using this site you agree to our terms", does not count.
_BY_USE = _any(
    r"continu(?:ed|ing|e|al)\s+(?:to\s+)?(?:\w+\s+){0,3}(?:use|usage|using|access|accessing|browse|browsing|hold)",
    r"(?:use|usage|access)\s+(?:of\s+)?[^.]{0,80}\b(?:after|following)",
    r"by (?:using|accessing|browsing|installing)\b(?![^.]*\b(?:agree(?:ing)? to|accept|bound by)\b[^.]*\bterms\b)", r"by (?:submitting|signing up|opting in)",
    r"(?:shall|will|would) be (?:deemed|considered|construed|treated)", r"deemed (?:accept\w*|agree\w*|consent\w*|to (?:have )?\w+)", r"agree to receive",
)
_AGREED = _any(r"accept(?:s|ed|ance|ing)?", r"consent(?:s|ed|ing)?", r"agree(?:s|d|ment|ing)?", r"bound by")

# A label needs one of its groups, and every pattern in that group.
_REQUIRED: dict[str, tuple[tuple[re.Pattern, ...], ...]] = {
    "fee_burial": ((_FEE, _ELSEWHERE), (_MONEY, _EXTRA)),
    "auto_renewal_trap": ((_RENEWAL,),),
    "urgency_language": ((_URGENCY,),),
    "ambiguous_opt_out": ((_OPT_OUT,), (_BY_USE, _AGREED)),
    "misleading_free": ((_FREE, _CATCH),),
}


def find_evidence(label: str, sentence: str) -> list[str]:
    """Return the wording that supports a classifier label, in page order.

    Args:
        label: A label the trained classifier can give.
        sentence: Clause text.

    Returns:
        The matched phrases, or an empty list when the label is unsupported.
    """
    for group in _REQUIRED[label]:
        matches = [list(pattern.finditer(sentence)) for pattern in group]
        if all(matches):
            ordered = sorted((m for found in matches for m in found), key=lambda m: m.start())
            return list(dict.fromkeys(m.group().strip() for m in ordered))
    return []
