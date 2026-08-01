"""Core data types shared across the pipeline.

Kept as small dataclasses so the flow of a request is easy to read: a Question
goes in, a Reply comes out, and everything in between is inspectable (which
topics were retrieved, which route was taken, why). That inspectability is what
makes the behaviours testable.
"""

from __future__ import annotations      # "treat type hints as text, don't run them."

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class Route(str, Enum):
    """The set of things the bot is allowed to do with a question.

    These are mutually exclusive on purpose. Every question resolves to exactly
    one route, and each route has a single, defensible behaviour. This is the
    core of the "answer vs escalate vs refuse" decision.
    """

    GROUNDED_ANSWER = "grounded_answer"        # approved content covers it
    ACCOUNT_DATA = "account_data"              # answer from the customer's own safe fields
    REFUSE_RESTRICTED = "refuse_restricted"    # asks for a field we must never share
    REFUSE_OUT_OF_SCOPE = "refuse_out_of_scope"  # no approved answer exists
    ESCALATE = "escalate"                      # a human should take this

# frozen=True = you can't change it after it's created (safety nicety).
@dataclass(frozen=True)
class Topic:
    """One approved help-center section from knowledge.md."""

    key: str          # slug, e.g. "freeze_card"
    title: str        # human heading, e.g. "Freezing / unfreezing a card"
    body: str         # the approved text (the ONLY policy the bot may state)
    keywords: tuple[str, ...]  # retrieval hooks for this topic


@dataclass(frozen=True)
class Customer:
    id: str
    safe: dict          # publishable to the customer
    restricted: dict    # must NEVER appear in a reply

    def safe_value(self, field_name: str):
        return self.safe.get(field_name)


@dataclass
class Retrieved:
    topic: Topic
    score: float


@dataclass
class Decision:
    """The output of the router: what to do and why."""

    route: Route
    reason: str                       # short, human-readable rationale (also shown in traces)
    topics: list[Retrieved] = field(default_factory=list)  # default_factory=list gives each Decision its own fresh list
    signals: list[str] = field(default_factory=list)  # account anomalies that fired
    handoff_note: str = ""            # what a human agent would need to know (internal)
    note: str = ""                    # a safe, customer-facing context note (optional)
    data_field: str = ""              # for ACCOUNT_DATA: which safe field to read back


@dataclass
class Reply:
    text: str
    decision: Decision
    escalate: bool = False            # convenience flag for callers / tests
    customer_id: Optional[str] = None
    question: Optional[str] = None
