"""Match a question to approved topics.

Deliberately lexical (keyword/alias matching), not embeddings. The approved
corpus is six short topics; a vector store would be more machinery to reason
about, harder to test deterministically, and no more accurate at this size. The
decision that matters here is the *threshold*: retrieval must be willing to
return nothing. "No topic matched" is a first-class outcome that drives the
refuse-vs-answer split, so I would rather miss a weak match than fabricate one.
"""

from __future__ import annotations

import re

from .models import Retrieved, Topic

# A match only counts if the whole keyword phrase appears as a word boundary.
# Substring matching would let "card" inside "discard" or "pan" inside "japan"
# fire the wrong topic.
def _mentions(question: str, phrase: str) -> bool:
    pattern = r"\b" + re.escape(phrase.lower()) + r"\b"
    return re.search(pattern, question) is not None


def retrieve(question: str, topics: list[Topic]) -> list[Retrieved]:
    q = question.lower()
    hits: list[Retrieved] = []
    for topic in topics:
        matched = [kw for kw in topic.keywords if _mentions(q, kw)]
        if matched:
            # Score by how specific the match is: a longer matched phrase
            # ("tap to pay") is stronger evidence than a single word.
            score = sum(len(kw.split()) for kw in matched)
            hits.append(Retrieved(topic=topic, score=float(score)))
    hits.sort(key=lambda r: r.score, reverse=True)
    return hits
