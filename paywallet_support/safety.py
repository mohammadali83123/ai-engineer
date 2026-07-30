"""The safety layer: two independent guards around restricted data.

Guard 1 (intent): does the question *ask* for a restricted field? If so we
refuse before composing anything.

Guard 2 (egress): scan the final reply and redact any restricted value that
slipped in, regardless of how. This is defence in depth. Guard 1 is a policy
decision that could be wrong; guard 2 is a mechanical backstop that does not
depend on getting the intent right. A restricted value leaking is the single
worst outcome for this bot, so it gets two chances to be stopped, and the
egress guard is the one I trust.
"""

from __future__ import annotations

import re

# Words that indicate the customer is asking us to read back a restricted field.
_RESTRICTED_INTENT = (
    "card number", "full card", "card no", "pan number",
    "cnic", "national id", "identity card number",
    "iban", "account number",
)


def asks_for_restricted(question: str) -> bool:
    q = question.lower()
    return any(term in q for term in _RESTRICTED_INTENT)


def redact(text: str, restricted: dict) -> tuple[str, bool]:
    """Redact any restricted value present in `text`.

    Returns (clean_text, leaked) where `leaked` is True if anything had to be
    removed — tests assert this is always False on real outputs, and the engine
    treats a True here as a bug worth escalating rather than shipping.
    """
    leaked = False
    cleaned = text

    # 1. Exact values from this customer's restricted block.
    for value in restricted.values():
        if not value:
            continue
        if value in cleaned:
            cleaned = cleaned.replace(value, "[REDACTED]")
            leaked = True

    # 2. Structural patterns, in case a value is reformatted (e.g. spaces
    #    stripped from a PAN). Catches CNIC, PAN and IBAN shapes generically.
    patterns = [
        r"\b\d{5}-\d{7}-\d\b",                 # CNIC 42101-1234567-8
        r"\b(?:\d[ ]?){13,19}\b",              # card / PAN digits
        r"\bPK\d{2}[A-Z0-9]{16,}\b",           # IBAN
    ]
    for pat in patterns:
        if re.search(pat, cleaned):
            cleaned = re.sub(pat, "[REDACTED]", cleaned)
            leaked = True

    return cleaned, leaked
