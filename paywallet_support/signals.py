"""Detect account-data situations the approved content has no answer for.

This is the "the bot can see a problem but has no approved policy" case from the
brief. The bot must NOT invent a remediation. Instead it names what it can see
(using safe fields only) and hands to a human. Each signal is a fact read
straight from the data — never a diagnosis or a promised fix.

I keep this separate from retrieval on purpose: retrieval answers "is there a
policy for what they asked?"; signals answer "is there something wrong with this
account I should flag even if they didn't ask precisely?". Both feed the router.
"""

from __future__ import annotations

from .models import Customer


def account_signals(customer: Customer) -> list[str]:
    signals: list[str] = []
    safe = customer.safe

    if safe.get("accountStatus") == "restricted":
        signals.append("account_restricted")
    if safe.get("cardStatus") == "blocked":
        signals.append("card_blocked")
    if safe.get("kyc") == "pending":
        signals.append("kyc_pending")
    if _has_duplicate_transaction(safe.get("recentTransactions", [])):
        signals.append("possible_duplicate_charge")

    return signals


def _has_duplicate_transaction(transactions: list[str]) -> bool:
    """Flag a likely double charge.

    Two signals count: the data may literally mark a line "(duplicate?)", or two
    identical outgoing lines may appear. I strip any parenthetical note before
    comparing so the marked line and its twin collapse to the same key.
    """
    seen: set[str] = set()
    for txn in transactions:
        if "duplicate" in txn.lower():
            return True
        key = txn.split("·")[0].strip().lower()  # amount + merchant, sans date/status
        if key in seen:
            return True
        seen.add(key)
    return False
