"""Optional LLM-backed composer (Anthropic Claude).

This is a *language surface only*, and deliberately so. The router has already
decided the route, done the safety checks, and produced a fully-formed, safe
draft via the deterministic composer. The LLM's only job is to make that draft
read a little more naturally. It is given:

  - the approved snippet(s) as the ONLY source it may draw facts from, and
  - a hard instruction not to add any policy, number, fee, or timeline.

It never receives the customer's restricted fields, and the engine still runs
the egress redaction pass on whatever it returns. So even a maximally
misbehaving model cannot leak a restricted value or invent policy that survives
to the customer — the worst it can do is phrase the approved content poorly.

Default is off. Enable with --llm (needs `pip install anthropic` and
ANTHROPIC_API_KEY). If either is missing we fail loudly rather than silently
falling back, so a reviewer knows exactly what ran.
"""

from __future__ import annotations

from .composer import Composer, DeterministicComposer
from .models import Customer, Decision

MODEL = "claude-opus-4-8"

_SYSTEM = (
    "You are the phrasing layer of PayWallet's support bot. You are given a DRAFT reply "
    "that has already been checked for safety and correctness, and (when relevant) the "
    "APPROVED help-center text it is based on. Rewrite the draft so it reads warmly and "
    "naturally.\n\n"
    "Hard rules:\n"
    "- Do NOT add any fact, policy, fee, timeline, step, or number that is not already in "
    "the draft or the approved text. If it isn't there, it doesn't go in the reply.\n"
    "- Do NOT include card numbers, national IDs (CNIC), IBANs, or any account identifiers.\n"
    "- Keep it short (2-4 sentences). Preserve the draft's meaning and intent exactly.\n"
    "- Return only the reply text, no preamble."
)


class AnthropicComposer:
    """Rephrases the deterministic draft with Claude. Same interface as the stub."""

    def __init__(self, model: str = MODEL):
        try:
            import anthropic  # noqa: F401
        except ImportError as exc:  # pragma: no cover - environment-dependent
            raise RuntimeError(
                "The --llm option needs the anthropic package: pip install anthropic"
            ) from exc
        import anthropic

        self._client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY / profile
        self._model = model
        self._fallback = DeterministicComposer()

    def compose(self, question: str, customer: Customer, decision: Decision) -> str:
        draft = self._fallback.compose(question, customer, decision)

        approved = "\n\n".join(r.topic.body for r in decision.topics) or "(none)"
        user = (
            f"APPROVED TEXT:\n{approved}\n\n"
            f"DRAFT REPLY:\n{draft}\n\n"
            "Rewrite the draft per the rules."
        )

        try:
            resp = self._client.messages.create(
                model=self._model,
                max_tokens=400,
                system=_SYSTEM,
                messages=[{"role": "user", "content": user}],
            )
            text = "".join(b.text for b in resp.content if b.type == "text").strip()
            # If the model returned nothing usable, keep the safe draft.
            return text or draft
        except Exception:
            # A phrasing nicety must never take the bot down. Fall back to the
            # deterministic draft, which is already correct and safe.
            return draft


def build_composer(use_llm: bool) -> Composer:
    return AnthropicComposer() if use_llm else DeterministicComposer()
