# ASSUMPTIONS

The materials are deliberately incomplete, so I had to fill gaps. Every assumption
I made is listed here with the reasoning, so a reviewer can challenge any of them
directly. Where an assumption drove a behaviour, I've linked it to the relevant
decision in [DECISIONS.md](DECISIONS.md).

## About the product and data

1. **PayWallet is a Pakistani consumer fintech wallet.** Everything points to it:
   PKR balances, CNIC (Pakistan's national ID), IBANs with a `PK…PAYW` prefix, and
   a roman-Urdu test question. This shapes the multilingual handling (Decision 6)
   and what counts as a restricted identifier (CNIC/PAN/IBAN).

2. **The `safe` / `restricted` split in `customers.json` is authoritative.** I treat
   the labels as the policy rather than re-deriving sensitivity myself. `safe`
   fields (name, balance, account/card status, KYC status, recent transactions) are
   publishable to that customer; `restricted` (CNIC, PAN, IBAN) never appears in a
   reply. (Decision 3)

3. **A customer only ever asks about their own account.** The request is
   `(customer_id, question)`; I assume `customer_id` is already authenticated
   upstream and I'm serving that person. I do **not** assume the id is always valid —
   an unknown id fails closed to a human (Decision 7).

4. **`recentTransactions` is a display string, not structured data.** So duplicate
   detection is heuristic (identical amount+merchant lines, or the literal
   "(duplicate?)" marker). Flagged as a known limitation in Decision 4/DECISIONS.

5. **`accountStatus: "restricted"`, `cardStatus: "blocked"`, and `kyc: "pending"`
   are problems with no approved self-service fix.** `knowledge.md` has nothing on
   remediating them, so I treat them as escalation signals rather than inventing
   steps. (Decision 4)

6. **`knowledge.md` is the complete and only approved policy.** If it isn't in
   there, the bot has no basis to state it — full stop. There is no "general
   knowledge" fallback about PayWallet. (Decision 1)

## About scope and behaviour

7. **"Approved answer" means the topic, not the exact wording.** The bot may
   rephrase approved content for tone, but must not add facts. This is what lets the
   optional LLM composer rephrase safely. (Decision 0)

8. **Out-of-scope product questions (savings, crypto) should be refused, not
   escalated.** I assume there's no human queue whose job is to answer "do you offer
   crypto" — that's a "we don't have this / no info" refusal, distinct from a
   customer whose account is stuck (which does need a human). (Decision 5)

9. **Answering in the customer's language is desirable but secondary.** I assume
   getting the *routing* right across languages matters more than producing a
   perfectly localised reply, so I route language-agnostically and mirror the reply
   language only where I have vetted approved wording. (Decision 6)

10. **Mentioning a relevant safe fact alongside a policy answer is acceptable.** For
    the tap-to-pay question I volunteer that the card is frozen. I assume this is
    helpful rather than an over-reach — but I flag it as a genuine judgment call in
    DECISIONS ("What I'm unsure about").

## About the exercise itself

11. **The LLM is not being graded, so a deterministic stub is the primary path.**
    The brief says this explicitly. The real Claude integration is present but
    optional and off by default, so the whole system runs and is fully testable with
    no API key. (Decision 0)

12. **"At scale" and the live-data concerns belong to Part 2, not Part 1.** Part 1 is
    a decision demo over local fixtures; auth, data governance, latency, and
    residency are addressed in the design note ([docs/PART2-DESIGN.md](docs/PART2-DESIGN.md)),
    not built into the toy.

## Environment / tooling

13. **Python 3.10+ with the standard library only for the core.** Tests run under
    `unittest` with zero third-party dependencies so a reviewer can run everything
    immediately. `anthropic` is needed **only** for the optional `--llm` path.
