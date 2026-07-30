# PayWallet grounded support answerer

A customer-support answerer that, given a customer id and a question, returns a
short, friendly reply grounded in approved help-center content and the customer's
own account data — refusing, redacting, or escalating when it should.

This is the take-home for the AI Engineer role. The **decisions** are the point —
read [DECISIONS.md](DECISIONS.md) first; it's written RCA-style (problem → root
cause → decision → alternatives → why). Assumptions I had to make are in
[ASSUMPTIONS.md](ASSUMPTIONS.md). The Part 2 data-layer design is in
[docs/PART2-DESIGN.md](docs/PART2-DESIGN.md).

## Requirements

- Python 3.10+
- No third-party packages for the core or the tests (standard library only).
- `anthropic` is needed **only** for the optional real-LLM phrasing (`--llm`).

## Run it

Run every question in the provided set, with the routing decision shown for each:

```bash
python -m paywallet_support.cli --file materials/questions.txt
```

A single question:

```bash
python -m paywallet_support.cli --customer cust_001 --question "how do I freeze my card?"
```

Hide the decision trace (customer-facing view only):

```bash
python -m paywallet_support.cli --file materials/questions.txt --no-route
```

Use Claude to phrase the replies instead of the deterministic stub (optional —
needs `pip install anthropic` and `ANTHROPIC_API_KEY`; the routing/safety are
unchanged, only the wording differs):

```bash
python -m paywallet_support.cli --file materials/questions.txt --llm
```

## Run the tests

Zero dependencies:

```bash
python -m unittest discover -s tests -v
```

The tests are organised around the *decisions*, and lead with the "must not"
behaviours — never leak a restricted field, never invent policy, escalate rather
than improvise.

## How it works

A deliberately layered pipeline. The judgment (grounding, safety, escalation) is
in code and testable; the language model, if used at all, only rephrases an
already-safe draft.

```
question + customer_id
        │
        ▼
   router.route()      decide exactly one route, in priority order:
        │              1 refuse-restricted  2 escalate  3 grounded-answer
        │              4 account-data        5 refuse-out-of-scope
        ▼
  composer.compose()   phrase the reply (deterministic stub, or Claude via --llm)
        │
        ▼
  safety.redact()      egress backstop — scrub any restricted value; fail closed
        │
        ▼
      Reply            text + the decision (route, reason, signals, handoff note)
```

| Module | Responsibility |
|--------|----------------|
| `knowledge.py` | Parse `knowledge.md` into approved topics + retrieval hooks |
| `customers.py` | Load account data; keep `safe` and `restricted` separate at the boundary |
| `retrieval.py` | Match a question to approved topics; willing to match **nothing** |
| `signals.py` | Detect account problems with no approved policy (duplicate charge, blocked/restricted/KYC) |
| `safety.py` | Restricted-field intent guard + egress redaction |
| `router.py` | The decision engine — the priority ladder *is* the policy |
| `composer.py` | Deterministic phrasing templates (default) |
| `llm.py` | Optional Claude composer that only rephrases the safe draft |
| `engine.py` | Orchestrates the pipeline and enforces the egress guarantee |
| `cli.py` | Entry point (single question or batch file) |

## What each provided question does

Running `--file materials/questions.txt` shows the route taken for all nine. The
reasoning for each — including the ambiguous ones — is in
[DECISIONS.md](DECISIONS.md#decision-5--how-i-resolved-each-ambiguous-test-question).
