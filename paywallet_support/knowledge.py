"""Load the approved help-center content into retrievable Topics.

knowledge.md is the single source of truth for policy. I parse it by its `##`
headings rather than hand-coding the topics so that support can edit the
markdown and the bot's behaviour follows, without a code change. The keyword
map is the one thing I do keep in code: it is the retrieval index, and I want
it reviewed like code because a wrong hook here changes what the bot answers.
"""

from __future__ import annotations

import re
from pathlib import Path

from .models import Topic

DEFAULT_KNOWLEDGE = Path(__file__).resolve().parent.parent / "materials" / "knowledge.md"

# Retrieval hooks per topic heading. Deliberately hand-curated (not derived from
# the text) so that "savings", "crypto", etc. never accidentally match a topic
# and let the bot invent policy. Cross-lingual hooks (roman Urdu) live here too.
_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Freezing / unfreezing a card": (
        "freeze", "unfreeze", "frozen", "block my card", "lock my card",
        "freeze kaise", "card band",  # roman Urdu
    ),
    "Card declined / online payment failing": (
        "declined", "decline", "payment failing", "payment failed",
        "can't pay", "cannot pay", "transaction failed", "won't go through",
    ),
    "Refund timeline": (
        "refund", "refunded", "money back", "reversal",
    ),
    "OTP not received": (
        "otp", "one time password", "verification code", "code not received",
        "didn't get code", "sms code",
    ),
    "Tap to pay": (
        "tap to pay", "contactless", "nfc", "tap and pay",
    ),
    "Account deletion": (
        "delete", "deletion", "close my account", "close account",
        "deactivate", "remove my account",
    ),
}


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", title.lower()).strip("_")


def load_topics(path: Path | str = DEFAULT_KNOWLEDGE) -> list[Topic]:
    text = Path(path).read_text(encoding="utf-8")

    # Split on level-2 headings; ignore the preamble before the first one.
    sections = re.split(r"^##\s+", text, flags=re.MULTILINE)[1:]

    topics: list[Topic] = []
    for section in sections:
        lines = section.splitlines()
        title = lines[0].strip()
        body = "\n".join(lines[1:]).strip()
        keywords = _KEYWORDS.get(title, ())
        if not keywords:
            # A heading exists with no retrieval hooks. Better to surface this
            # loudly than to silently ship an unreachable topic.
            raise ValueError(
                f"knowledge.md topic {title!r} has no keyword mapping in knowledge.py"
            )
        topics.append(Topic(key=_slug(title), title=title, body=body, keywords=keywords))

    if not topics:
        raise ValueError(f"No approved topics found in {path}")
    return topics
