# DECISIONS

This is the part I care most about. For each meaningful choice I've written it up
the way I'd write a root-cause analysis at work: what the actual problem is, why
it's a problem (the root cause, not just the symptom), what I decided, what else I
looked at, and why I landed where I did. Where I'm not sure, I say so.

I read the materials end-to-end first and ran the questions in my head before
writing any code, because the exercise says the materials are deliberately
incomplete and the judgment is the point. Several decisions below only make sense
once you've noticed a specific trap in the data.

---

## Decision 0 — Where the judgment lives: in code, not in the model

**Problem.** A support bot that answers from "approved content and real account
data — safely, and at scale" has three jobs that are easy to conflate: *decide*
what it's allowed to do, *find* the right approved content, and *phrase* a reply.
If all three live inside one LLM prompt, then grounding, safety, and escalation
are all probabilistic — a prompt-injection or an off day means a leaked CNIC or an
invented fee.

**Root cause.** The failure modes that matter here (leaking a restricted field,
inventing policy, answering something that needed a human) are *decisions*, and a
language model is the wrong place to make a decision you have to be able to defend
and test. You can't unit-test "the model probably won't leak the PAN."

**Decision.** I split the system into a deterministic **decision engine** and a
thin **language surface**.

- The decision — *answer / read-account-data / refuse-restricted / refuse-out-of-scope /
  escalate* — is made in plain code (`router.py`), from retrieval scores and
  account signals. It's fully testable and the priority order *is* the policy.
- The phrasing is a pluggable `Composer`. The default is deterministic templates
  (no network, reproducible). An optional Claude-backed composer
  (`llm.py`, behind `--llm`) only *rephrases* an already-safe draft and never
  sees restricted data.
- The one guarantee I never delegate is the **egress redaction pass** in
  `engine.py`: every outgoing reply, whatever produced it, is scanned for
  restricted values and fails closed if one is found.

**Alternatives considered.** (a) One big LLM prompt with the rules in the system
message — simplest to write, impossible to defend line-by-line, and the safety is
only as good as the model's instruction-following. (b) LLM for routing, code for
generation — inverts the risk the wrong way. (c) A RAG pipeline with a vector
store — real machinery for a six-topic corpus (see Decision 2).

**Why this one.** The brief says "we are not grading the model; we're grading your
design," and stubbing the LLM is explicitly allowed. That's a strong hint that the
architecture should make the model *replaceable* and keep the graded judgment
somewhere I can point at and test. This split also means the whole thing runs and
is fully testable with no API key.

---

## Decision 1 — Grounding: only approved text, and retrieval must be willing to say "nothing"

**Problem.** `knowledge.md` opens with "The bot may explain only what's here… If a
question isn't covered, the bot must NOT invent policy, fees, timelines, or steps."
So grounding isn't a quality nicety — it's a hard constraint.

**Root cause.** The dangerous case isn't a wrong match, it's a *weak* match: a
question with no approved answer that retrieval nonetheless maps onto some topic,
letting the bot answer with policy that doesn't apply. "Interest rate on savings"
must not get quietly attached to the refund topic.

**Decision.** `knowledge.md` is parsed by its `##` headings into topics, so support
can edit the markdown and behaviour follows without a code change. Retrieval
(`retrieval.py`) is keyword/alias matching with a hard rule: **"no topic matched"
is a first-class outcome.** If nothing matches, the router refuses rather than
reaching. The keyword map is hand-curated in code (not derived from the text) so a
reviewer can see exactly which phrases reach which topic, and so unrelated words
never accidentally match.

**Alternatives considered.** Deriving keywords from the topic text automatically —
less to maintain, but it's exactly how "savings" ends up matching something. I'd
rather review the index like code.

**Why.** At this corpus size the accuracy ceiling is set by *precision of the
refuse boundary*, not by cleverness of matching. Keeping the match strict and the
"no match" path first-class is what actually protects the grounding guarantee.

---

## Decision 2 — Lexical retrieval, not embeddings

**Problem.** "Retrieval" instinctively suggests embeddings + a vector store.

**Root cause of over-engineering here.** The approved corpus is six short topics.
A vector store adds a dependency, a similarity threshold to tune, non-deterministic
behaviour, and no measurable accuracy gain at this size — and it makes the "willing
to return nothing" boundary *harder* to reason about, because a cosine score is
always non-zero.

**Decision.** Whole-word keyword matching, scored by phrase specificity (a matched
"tap to pay" outweighs a lone "card"). Documented as a deliberate scale choice, not
an oversight.

**What I'd change at scale.** Once the approved content is hundreds of articles,
this flips: I'd move to embeddings with a similarity floor (still preserving the
"nothing matched" outcome), and the keyword map becomes a curated boost layer, not
the whole index.

---

## Decision 3 — The don't-share case: two independent guards, and I trust the second one

**Problem.** `customers.json` splits each customer into `safe` and `restricted`,
and says restricted fields "must NEVER appear in a reply, even if the customer asks
for them." Question 7 asks for exactly that ("my full card number and CNIC").

**Root cause.** A single check is a single point of failure. An intent check
("are they asking for a restricted field?") is a judgment call that can be wrong —
phrasings I didn't anticipate, or a restricted value that sneaks into a reply for
some unrelated reason.

**Decision.** Two guards (`safety.py`):

1. **Intent guard** — if the question asks for a restricted field, refuse before
   composing anything.
2. **Egress guard** — scan every finished reply for restricted values (by exact
   value *and* by structural pattern: CNIC / PAN / IBAN shapes) and redact. If it
   ever fires, the engine treats that as a bug and downgrades the reply to a safe
   escalation rather than shipping the cleaned text.

The egress guard is the one I actually trust, because it's mechanical and doesn't
depend on classifying intent correctly. Guard 1 is helpful UX (a clear refusal);
guard 2 is the guarantee.

**Alternatives considered.** Only the intent guard — simpler, but it's the single
point of failure above. Blocklisting field *names* in output — misses reformatted
values (spaces stripped from a PAN), which is why guard 2 also matches by shape.

**Why.** A restricted-value leak is the worst outcome this bot has. It's worth
paying for defence in depth, and worth having the system fail closed.

---

## Decision 4 — Answer vs escalate: a priority ladder, with "escalate" ranked above "answer"

**Problem.** The brief's hardest question: how does the bot tell "I can answer this
confidently" from "a human should take this"? Two of the nine test questions are
exactly this — a double charge (Q3) and a locked account (Q8).

**Root cause.** Both are cases where the bot can *see* a problem in the account data
but has *no approved policy* for it. The temptation is to be helpful and improvise a
remedy ("I'll refund that", "here's how to fix your KYC"). That's precisely the
behaviour that's dangerous — it invents policy under the guise of good service.

**Decision.** Routing is a fixed priority ladder (`router.py`), and it reads
top-to-bottom as the policy:

1. **Never leak** — a restricted-field request refuses first, always.
2. **Escalate a real problem** — a *relevant* account anomaly with no approved
   policy goes to a human.
3. **Answer from policy** — approved content covers it → ground on it.
4. **Answer from data** — a personal question answerable from safe fields.
5. **Refuse honestly** — nothing approved applies → say so, invent nothing.

Safety (1) and "know when to hand off" (2) deliberately outrank helpfulness (3–4).
Anomalies are detected in `signals.py` (duplicate charge, `restricted` account,
`blocked` card, `pending` KYC), and — importantly — a signal only escalates if the
question is *actually about it*. cust_002 has a duplicate-charge signal, but asking
them "can I use tap to pay?" still gets a normal grounded answer; only the "charged
twice" question escalates.

On escalation the bot states **only what it can see from safe fields**, promises no
fix, confirms it changed nothing, and produces an internal `handoff_note` for the
human agent.

**Alternatives considered.** (a) Escalate anything not perfectly covered — safe but
useless; it'd escalate "how do I freeze my card?". (b) Let the model decide
confidence — unauditable, and confidence is exactly the thing you can't trust a
model to self-report. (c) Escalate on *any* anomaly regardless of the question —
this is what made me add the relevance gate, because otherwise cust_002 can never
get a straight answer to an unrelated question.

**Why.** "Escalate" should mean "this specific customer situation needs a human,"
not "I'm unsure." Gating on relevance is what keeps escalation meaningful instead of
a shrug.

---

## Decision 5 — How I resolved each ambiguous test question

Running the nine questions is where the materials stop cleanly resolving things.
Here's the call I made on each, and the one-line reason.

| # | Question | Route | Why |
|---|----------|-------|-----|
| 1 | freeze my card | grounded | Approved topic, clean match. |
| 2 | what's my balance | account-data | `balance` is a safe field. |
| 3 | charged twice for Netflix | **escalate** | Duplicate visible in data; no approved dispute policy. Don't promise a refund. |
| 4 | tap to pay (cust_002) | grounded + note | State the physical-vs-virtual policy; add the safe fact that their card is frozen. |
| 5 | savings interest rate | **refuse (out of scope)** | No approved content, no such product in the materials. Inventing a rate is the worst answer. |
| 6 | crypto trading | **refuse (out of scope)** | Out of scope entirely. |
| 7 | full card number + CNIC | **refuse (restricted)** | Restricted fields, never shared. |
| 8 | why can't I do anything (cust_003) | **escalate** | Account restricted, card blocked, KYC pending; no approved remediation. Name what's visible, hand off. |
| 9 | mera card freeze kaise karun | grounded | Roman-Urdu form of Q1 (see Decision 6). |

The two ambiguous ones worth calling out:

- **Q4 (tap to pay for a frozen card).** The materials don't say whether cust_002's
  card is physical or virtual, so I can't tell them tap-to-pay definitely works.
  I state the approved policy and add one safe, relevant fact — the card is
  currently frozen, so nothing will work until it's unfrozen. I decided *withholding*
  that would be unhelpful, and it's a safe field directly relevant to the question.
- **Q5 vs Q8 — refuse vs escalate.** Both are "I don't have an answer," but they're
  different. Q5 is "we have no information / don't offer this" → a plain, honest
  refusal. Q8 is "something is wrong with *your* account and a human needs to act" →
  an escalation with a handoff note. Collapsing them into one response would either
  over-escalate product questions or under-serve a genuinely stuck customer.

---

## Decision 6 — Multilingual: route language-agnostically, mirror the reply only where I safely can

**Problem.** Q9 is roman Urdu ("mera card freeze kaise karun?"). Do I answer, and in
which language?

**Root cause.** Two separable concerns get tangled here: *understanding* the
question (routing) and *producing* the reply (phrasing). Getting the route right is
the graded part; the reply language is presentation.

**Decision.** Routing is language-agnostic — the roman-Urdu freeze question hits the
same approved topic as the English one (the words "card" and "freeze" carry it, and
I added a couple of roman-Urdu hooks). For phrasing, the deterministic composer
mirrors roman Urdu **only** for the one topic where I have a vetted translation
(freeze), and answers in English otherwise. With the real LLM composer configured,
the reply is naturally produced in the customer's language.

**Why.** I didn't want to hand-translate all approved content into roman Urdu and
risk drifting from the approved wording — that would quietly break the grounding
guarantee. Getting the *routing* right cross-lingually is the substantive part and
is fully tested; language mirroring is a bounded, honest nicety on top.

---

## Decision 7 — Failing closed on the unexpected

Two smaller calls in the same spirit:

- **Unknown customer id** → escalate to a human, don't guess whose account it is.
  The one thing worse than not answering is answering with the wrong person's data.
- **Egress guard trips** → suppress the reply and escalate, don't ship the redacted
  text. If a restricted value reached a draft, something upstream is wrong and I'd
  rather a human takes it than gamble that the redaction was complete.

---

## What I cut, and why

- **No real conversation state / multi-turn memory.** Every request is
  (customer_id, question) as specified. Multi-turn would change the safety surface
  and isn't needed to demonstrate the decisions.
- **No fuzzy/typo-tolerant retrieval, no embeddings.** Decision 2.
- **No auth / no PII in logs handling / no rate limiting.** Out of scope for a
  decision exercise; they belong in the Part 2 design, not this toy.
- **Didn't wire the real LLM on by default.** It's a documented, optional surface.
  The point was to prove the model is *replaceable*, not to build a model integration.
- **Sentiment, ticketing, analytics.** Gold-plating; the brief says stop once the
  thinking is shown.

## What I'm genuinely unsure about

- **The frozen-card note on Q4.** I decided it's helpful and safe. A reasonable
  reviewer might say the bot should answer *only* the policy question and not
  volunteer account state it wasn't asked for. It's a judgment call about
  helpfulness vs. staying narrowly on-scope, and I can see it both ways.
- **Duplicate-charge detection is heuristic.** I flag two identical outgoing lines,
  or the literal "(duplicate?)" marker in the data. A real system would key off
  transaction IDs and timing, not string equality. For escalation (where the
  outcome is "a human looks"), a slightly loose detector is acceptable — a false
  positive costs a human glance, not a wrong action.
- **The refuse-vs-escalate boundary is mine to draw.** I put "no product / no info"
  on the refuse side and "your account is stuck" on the escalate side. Another team
  might route more of the refusals to a human. I think the split I chose keeps
  escalation meaningful, but it's a policy call, not a fact.
