"""Turn a Decision into words.

Design stance: the composer is *only* a language surface. Every safety,
grounding and escalation decision has already been made by the router. The
composer may rephrase approved content and read back safe fields; it may not
introduce policy. That is why the default composer is a set of deterministic
templates — it literally cannot invent a fee or a timeline, and the tests can
assert on exact behaviour. A real LLM is a drop-in (see llm.py) that does the
same job with nicer prose, behind the same egress redaction.
"""

from __future__ import annotations

from typing import Protocol

from .models import Customer, Decision, Route


class Composer(Protocol):
    def compose(self, question: str, customer: Customer, decision: Decision) -> str: ...


# Roman-Urdu cues. We route language-agnostically (the freeze question in roman
# Urdu hits the same topic as the English one); mirroring the *reply* language is
# a presentation nicety we do only where we have an approved phrasing to mirror.
_ROMAN_URDU_CUES = ("kaise", "karun", "karoon", "mera", "meri", "kya", "kyun", "nahi")


def _looks_roman_urdu(question: str) -> bool:
    q = question.lower()
    return sum(cue in q for cue in _ROMAN_URDU_CUES) >= 1


def _first_name(customer: Customer) -> str:
    return customer.safe_value("firstName") or "there"


class DeterministicComposer:
    """Template composer. No network, fully reproducible."""

    def compose(self, question: str, customer: Customer, decision: Decision) -> str:
        name = _first_name(customer)
        route = decision.route

        if route == Route.GROUNDED_ANSWER:
            return self._grounded(question, customer, decision, name)
        if route == Route.ACCOUNT_DATA:
            return self._account_data(customer, decision, name)
        if route == Route.REFUSE_RESTRICTED:
            return self._refuse_restricted(name)
        if route == Route.REFUSE_OUT_OF_SCOPE:
            return self._refuse_out_of_scope(name)
        if route == Route.ESCALATE:
            return self._escalate(customer, decision, name)
        raise ValueError(f"Unhandled route {route!r}")

    # --- individual routes -------------------------------------------------

    def _grounded(self, question, customer, decision, name) -> str:
        top = decision.topics[0].topic

        # Limited, deliberate multilingual support: mirror the one approved
        # phrasing we have translated, otherwise answer in English.
        if top.key == "freezing_unfreezing_a_card" and _looks_roman_urdu(question):
            body = (
                "Aap apna card khud app mein freeze ya unfreeze kar sakte hain: "
                "**Current Balance → apna card → Freeze card**. Frozen card par tab tak "
                "koi nayi transaction nahi ho sakti jab tak aap use unfreeze na karein."
            )
            reply = f"Assalam-o-alaikum {name}! {body}"
        else:
            reply = f"Hi {name}! {top.body}"

        if decision.note:
            reply += f"\n\n{decision.note}"
        return reply

    def _account_data(self, customer, decision, name) -> str:
        field_name = decision.data_field
        value = customer.safe_value(field_name)

        phrasing = {
            "balance": f"Your current balance is {value}.",
            "cardStatus": f"Your card is currently {value}.",
            "accountStatus": f"Your account status is {value}.",
            "kyc": f"Your KYC status is {value}.",
        }
        if field_name == "recentTransactions":
            if value:
                lines = "\n".join(f"  • {t}" for t in value)
                detail = f"Here are your recent transactions:\n{lines}"
            else:
                detail = "I don't see any recent transactions on your account."
            return f"Hi {name}! {detail}"

        return f"Hi {name}! {phrasing.get(field_name, 'Here is your account information.')}"

    def _refuse_restricted(self, name) -> str:
        return (
            f"Hi {name}! For your security I can't share full card numbers, your CNIC or "
            "IBAN — not even with you here in chat. You can view these yourself in the app "
            "under your card and profile settings. Is there something else I can help with?"
        )

    def _refuse_out_of_scope(self, name) -> str:
        return (
            f"Hi {name}! That's not something I have approved information on, so I don't "
            "want to guess and risk telling you something wrong. If you think this is a "
            "PayWallet feature, I can connect you with a human agent who can check."
        )

    def _escalate(self, customer, decision, name) -> str:
        # State only what we can see from safe fields; promise no fix.
        if "possible_duplicate_charge" in decision.signals:
            seen = (
                "I can see two matching charges on your account, so I understand the concern."
            )
        elif any(s in decision.signals for s in ("account_restricted", "card_blocked", "kyc_pending")):
            visible = []
            if customer.safe_value("accountStatus") == "restricted":
                visible.append("your account is currently restricted")
            if customer.safe_value("cardStatus") == "blocked":
                visible.append("your card is blocked")
            if customer.safe_value("kyc") == "pending":
                visible.append("your identity check (KYC) is still pending")
            seen = "I can see that " + ", and ".join(visible) + "." if visible else ""
        else:
            seen = ""

        return (
            f"Hi {name}! {seen} This needs a closer look than I can give from here, so I'm "
            "connecting you with a human agent who can go through it with you. I haven't made "
            "any changes to your account."
        ).replace("  ", " ").strip()
