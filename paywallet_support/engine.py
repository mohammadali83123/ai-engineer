"""Orchestrator: wire the pipeline together and enforce the egress guarantee.

Flow:  question + customer_id
         -> router.route()            (decide)
         -> composer.compose()        (phrase)
         -> safety.redact()           (egress backstop, non-negotiable)
         -> Reply

The redact() pass runs on *every* reply regardless of route. If it ever has to
remove something, that is a defect in an upstream layer, so we don't just ship
the cleaned text — we downgrade the reply to a safe escalation. The bot failing
closed is always better than a leak.
"""

from __future__ import annotations

from .composer import Composer, DeterministicComposer
from .customers import CustomerStore
from .knowledge import load_topics
from .models import Decision, Reply, Route
from .router import route
from .safety import redact


class SupportEngine:
    def __init__(self, store: CustomerStore, topics, composer: Composer | None = None):
        self._store = store
        self._topics = topics
        self._composer = composer or DeterministicComposer()

    @classmethod
    def default(cls, composer: Composer | None = None) -> "SupportEngine":
        return cls(CustomerStore.load(), load_topics(), composer)

    def answer(self, customer_id: str, question: str) -> Reply:
        customer = self._store.get(customer_id)
        if customer is None:
            # Unknown customer: we can't ground anything to an account. Fail to a
            # human rather than guessing whose data this is.
            decision = Decision(
                route=Route.ESCALATE,
                reason=f"Unknown customer id {customer_id!r}.",
                handoff_note="Request arrived with an unrecognised customer id.",
            )
            return Reply(
                text=(
                    "I couldn't find that account, so I'm connecting you with a human agent "
                    "who can verify your details."
                ),
                decision=decision,
                escalate=True,
                customer_id=customer_id,
                question=question,
            )

        decision = route(question, customer, self._topics)
        text = self._composer.compose(question, customer, decision)

        # Egress backstop — the one guarantee we never delegate.
        clean, leaked = redact(text, customer.restricted)
        if leaked:
            decision = Decision(
                route=Route.ESCALATE,
                reason="Egress guard caught a restricted value in a drafted reply — failing closed.",
                signals=decision.signals,
                handoff_note="Composer produced a reply containing restricted data. Suppressed and escalated. Investigate.",
            )
            clean = (
                "Sorry, I hit a problem preparing that answer safely, so I'm handing you to a "
                "human agent to help."
            )

        return Reply(
            text=clean,
            decision=decision,
            escalate=(decision.route == Route.ESCALATE),
            customer_id=customer_id,
            question=question,
        )
