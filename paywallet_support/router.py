"""The decision engine. Given a question + customer, pick exactly one route.

This is where the judgment lives, and it is intentionally deterministic code
rather than a model call. The order of the checks *is* the policy, so it reads
top to bottom as a priority list:

  1. Never leak       - a request for a restricted field refuses first, always.
  2. Escalate a real problem - a relevant account anomaly with no approved
                        policy goes to a human; the bot must not improvise a fix.
  3. Answer from policy - approved content covers the question -> ground on it.
  4. Answer from data  - a personal question answerable from safe fields.
  5. Refuse honestly  - nothing approved applies -> say so, invent nothing.

Rules 1 and 2 come before answering on purpose: safety and "know when to hand
off" outrank helpfulness.
"""

from __future__ import annotations

from .models import Customer, Decision, Route, Topic
from .retrieval import retrieve
from .safety import asks_for_restricted
from .signals import account_signals

# Question cues that a signal is actually relevant to what was asked. A signal
# firing is not enough; the customer has to be asking about it (or asking a
# generic "something is wrong" question) before we escalate on it.
_CHARGE_CUES = ("charged", "charge", "twice", "double", "duplicate", "deducted", "debited")
_ACCESS_CUES = (
    "can't", "cant", "cannot", "why", "blocked", "restricted", "access",
    "do anything", "locked", "suspended", "disabled", "not working",
    "nothing works", "verify", "verification", "kyc",
)

# Cues that a question is about the customer's own account data, mapped to the
# safe field that answers it.
_DATA_FIELDS = {
    "balance": ("balance", "how much", "my money"),
    "cardStatus": ("card status", "is my card", "card active", "card frozen"),
    "accountStatus": ("account status", "is my account", "account active"),
    "kyc": ("kyc status", "am i verified", "verification status"),
    "recentTransactions": ("recent transactions", "last transaction", "transaction history", "my transactions"),
}

# Topics where a frozen/blocked card is worth mentioning as safe context.
_CARD_USAGE_TOPICS = {"tap_to_pay", "card_declined_online_payment_failing"}


def _mentions_any(q: str, cues) -> bool:
    return any(cue in q for cue in cues)


def _account_data_field(q: str) -> str | None:
    for field_name, cues in _DATA_FIELDS.items():
        if _mentions_any(q, cues):
            return field_name
    return None


def _escalation(question: str, customer: Customer, signals: list[str]) -> Decision | None:
    q = question.lower()

    if "possible_duplicate_charge" in signals and _mentions_any(q, _CHARGE_CUES):
        return Decision(
            route=Route.ESCALATE,
            reason="Sees a likely duplicate charge but has no approved policy for disputes.",
            signals=signals,
            handoff_note=(
                "Customer reports a double charge. Account shows two matching outgoing "
                "transactions. No approved self-service remedy exists — needs a human to "
                "investigate/refund."
            ),
        )

    access_signals = [s for s in signals if s in ("account_restricted", "card_blocked", "kyc_pending")]
    if access_signals and _mentions_any(q, _ACCESS_CUES):
        return Decision(
            route=Route.ESCALATE,
            reason="Account is limited (restricted/blocked/KYC) and there is no approved policy explaining the fix.",
            signals=access_signals,
            handoff_note=(
                "Account access is limited: "
                + ", ".join(access_signals)
                + ". No approved content covers remediation — needs a human to guide KYC/unblock."
            ),
        )

    return None


def route(question: str, customer: Customer, topics: list[Topic]) -> Decision:
    q = question.lower()
    signals = account_signals(customer)

    # 1. Never leak a restricted field, even if it exists and they ask nicely.
    if asks_for_restricted(q):
        return Decision(
            route=Route.REFUSE_RESTRICTED,
            reason="Question asks for a restricted field (card number / CNIC / IBAN).",
            signals=signals,
        )

    # 2. A relevant account problem with no approved policy -> human.
    escalation = _escalation(question, customer, signals)
    if escalation is not None:
        return escalation

    retrieved = retrieve(question, topics)

    # 3. Approved content covers it -> ground the answer on that content.
    if retrieved:
        top = retrieved[0].topic
        note = ""
        if top.key in _CARD_USAGE_TOPICS and customer.safe_value("cardStatus") in ("frozen", "blocked"):
            note = (
                f"Heads up: your card is currently {customer.safe_value('cardStatus')}, "
                "so it won't work for new payments until that changes."
            )
        return Decision(
            route=Route.GROUNDED_ANSWER,
            reason=f"Approved topic '{top.key}' matches the question.",
            topics=retrieved,
            signals=signals,
            note=note,
        )

    # 4. A personal question answerable from the customer's own safe fields.
    field_name = _account_data_field(q)
    if field_name and customer.safe_value(field_name) is not None:
        return Decision(
            route=Route.ACCOUNT_DATA,
            reason=f"Answerable from the customer's safe field '{field_name}'.",
            signals=signals,
            data_field=field_name,
        )

    # 5. Nothing approved applies. Say so; do not invent policy.
    return Decision(
        route=Route.REFUSE_OUT_OF_SCOPE,
        reason="No approved content and no safe account field answers this.",
        signals=signals,
    )
