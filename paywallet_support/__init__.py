"""PayWallet grounded support answerer.

A small, deliberately layered pipeline: retrieve approved content -> decide what
the bot is allowed to do -> phrase the reply. The judgment (grounding, safety,
escalation) lives in code, not in the language model. See DECISIONS.md for why.
"""
