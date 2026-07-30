# Part 2 — A scalable, governed data layer (design)

## The problem, stated honestly

Today the bot gets a customer's account data by **scraping other microservices'
logs out of a log store**. That's brittle and ungoverned in three specific ways,
and it's worth naming them precisely because they drive the whole design:

1. **No contract.** Log lines aren't an API. A field rename in an upstream service
   silently breaks the bot, and nobody who owns that service knows the bot depends
   on their logs.
2. **No authorization.** A log store has one access level: "can read logs." There's
   nothing stopping the bot from reading *any* customer's data, or a field it should
   never see (a full PAN, a raw KYC document). The safe/restricted distinction from
   Part 1 has no enforcement point.
3. **No freshness or truth guarantee.** Logs are a side effect, not a source of
   truth. A balance in a log line is whatever was true when that line was written.

So the goal isn't "a faster way to read logs." It's: **the bot asks the service
that owns each fact, over a governed contract, for exactly one customer, and only
for the fields it's allowed to see.** Everything below follows from that sentence.

## Position: who owns what, and how it's exposed

Each fact has exactly one owning service, and that service exposes it over a
versioned, read contract. The bot never talks to a database it doesn't own.

| Data | Owning service | Exposed as |
|------|----------------|------------|
| Balance, transactions | Ledger / Payments | gRPC/REST read API, per-field |
| Card status (active/frozen/blocked), tap-to-pay eligibility | Cards | read API |
| KYC status (verified/pending) + *derived* flags only | Identity/KYC | read API — **never** raw documents or CNIC |
| Account status | Accounts | read API |
| Behavioural analytics (engagement, funnel signals) | Product-analytics tool | read API, **eventually-consistent, non-authoritative** |

Two firm positions here:

- **The bot is a read-only consumer.** It never writes. Any action (issue a refund,
  unblock a card) goes back through the owning service's own write path with its own
  authorization — the bot escalates to a human or a separate action service, exactly
  as Part 1 does.
- **Owning services publish a "safe projection."** Each service exposes a
  bot-facing view that returns *only* customer-shareable fields. Restricted fields
  (raw PAN, CNIC, KYC images) simply aren't in the contract the bot can call. This
  is the Part 1 safe/restricted split, moved to the source and enforced by the data
  owner instead of by a scrubber at the edge.

## Architecture

A thin **Customer Data Gateway** (a BFF for the bot) sits between the bot and the
owning services. It is the single place where identity, authorization, field
governance, fan-out, timeouts, and residency routing are enforced — so those
concerns live in one auditable component, not smeared across every caller.

```mermaid
flowchart TB
    subgraph Bot["Support AI (Part 1 engine)"]
      R[router / decision engine]
    end

    subgraph GW["Customer Data Gateway (BFF)"]
      A[AuthZ + identity binding]
      F[field-level policy filter]
      O[fan-out + timeout + circuit breakers]
      C[(short-TTL cache)]
    end

    subgraph Owners["Owning services (source of truth)"]
      L[Ledger / Payments]
      CD[Cards]
      K[Identity / KYC]
      AC[Accounts]
    end

    PA[Product-analytics tool<br/>eventually consistent]

    R -->|"scoped token<br/>(customer_id, purpose, fields)"| A
    A --> F --> O
    O -->|per-customer, per-field| L
    O --> CD
    O --> K
    O --> AC
    O -.->|best-effort| PA
    O <--> C
```

The gateway returns a single **safe, partial** customer view to the bot: a typed
object where each field is either present, or explicitly marked *unavailable*
(never silently absent — see "when a service is down").

## Guarantee 1 — never the wrong customer, never a forbidden field

This is the guarantee that matters most, so it's enforced in two independent places
(the same defence-in-depth stance as Part 1's two safety guards).

- **Identity is bound to a token, not a request parameter.** The bot presents a
  short-lived token minted for one authenticated `customer_id` and a declared
  *purpose* ("support-answer"). The gateway derives the customer from the token and
  **ignores any customer id in the request body.** There is no code path where the
  bot can pass a different id than the one it was authorized for — the class of "off
  by one customer" bug is designed out, not guarded against.
- **Field-level policy at the gateway.** The token's scope enumerates the fields
  this purpose may read. The gateway drops anything outside that scope before the
  response is assembled, and requests to owning services only ask for in-scope
  fields.
- **Restricted fields aren't in the contract.** Even if both checks above failed,
  the bot-facing projections don't expose raw PAN/CNIC/KYC documents at all, so
  there's nothing to leak.
- **Egress backstop stays.** Part 1's redaction pass remains the last line — a
  mechanical check that no restricted-shaped value ever reaches a reply, independent
  of whether the gateway got the policy right.

Every gateway response is logged with `customer_id`, purpose, fields returned, and
the requesting bot identity — so "who read what about whom" is auditable, which the
log-scraping approach could never answer.

## Guarantee 2 — a service is slow or down mid-answer

**Position: degrade, never hang, never guess.** A support answer is
latency-sensitive; one slow dependency must not block the reply.

- Every downstream call has a **tight per-service timeout** and a **circuit
  breaker**. Fan-out is parallel, and the gateway returns after a **global
  deadline** with whatever came back in time.
- A missing field comes back **explicitly marked unavailable**, not absent. This
  matters because it maps straight onto Part 1's routing: the bot can answer the
  parts it has, and for the missing part it does the honest thing — "I can't see
  your balance right now" and, if the question depended on it, **escalate**. It
  never fabricates or serves stale-as-if-fresh data.
- **Short-TTL cache**, per customer, for read-heavy fields (seconds to low minutes),
  with the freshness stamped on the field so the bot can decide whether it's good
  enough for the question asked. Balance for "roughly how much do I have" tolerates
  a few seconds; it wouldn't be authoritative for a dispute (which escalates anyway).
- **Analytics is always best-effort.** It's non-authoritative by definition, so its
  breaker failing open costs the bot nothing.

## Guarantee 3 — data residency for financial data

**Position: financial data stays in its region of origin, and processing follows
the data.** For a Pakistani wallet, PKR balances, CNIC-linked identity, and
transactions are subject to local data-protection and central-bank rules.

- Owning services and their stores are **region-pinned**. The gateway is deployed
  **per region** and only ever calls same-region owners; there's no cross-region
  data path for authoritative financial fields.
- The **LLM is the sharp edge here.** If phrasing is done by a hosted model, region
  boundaries and any zero-data-retention requirements have to be honored for that
  call, and I'd send the model only the *minimum* — the safe projection, never
  restricted fields — with the option to keep phrasing fully in-region (or on the
  deterministic composer) where policy forbids egress. This is exactly why Part 1
  keeps the model as a replaceable phrasing layer: residency policy can force it
  off, or onto an in-region deployment, without touching the decision logic.
- The audit log is region-local too.

## Adding a new data signal later

**Position: adding a signal is a config + contract change, not a bot rewrite.** The
gateway is the seam that makes this true.

To add, say, "recent dispute count":

1. The owning service adds it to its safe projection (a versioned, additive contract
   change — old fields never break).
2. It's registered in the gateway's field-policy catalog and added to the
   support-purpose scope.
3. The bot opts in by requesting the field; the router gains a rule that uses it.

No other consumer is affected, and no service learns about a new consumer by
having its logs scraped. Contracts are versioned and additive; a breaking change is
a new version the gateway adopts deliberately.

## Scaling as services and AI use-cases multiply

- **Purpose-scoped tokens generalize.** A new AI use-case (fraud triage, a
  proactive nudge bot) gets its *own* purpose with its *own* field scope. The
  support bot can read balance; the nudge bot maybe can't. Governance scales per
  use-case instead of "any AI can read anything."
- **The gateway is stateless and horizontally scalable**; owning services already
  scale on their own. The short-TTL cache absorbs read bursts (many concurrent
  support sessions about the same popular merchant outage, say).
- **One policy catalog, many consumers.** Field governance, residency routing, and
  audit are defined once in the gateway and inherited by every AI use-case, rather
  than re-implemented (inconsistently) in each.

## Trade-offs and what I'd deliberately defer

- **The gateway is a new dependency and a potential bottleneck.** I accept that: a
  single governed choke point is exactly what makes authorization, field policy,
  residency, and audit enforceable and auditable. The alternative — every bot
  calling every service directly — spreads those concerns across N callers and
  guarantees they drift. I'd keep the gateway thin and boring, and invest in its
  availability.
- **Cache freshness vs. truth.** I cache only non-authoritative-enough reads and
  stamp freshness; anything where being wrong is costly (disputes, anything that
  triggers an action) bypasses cache and/or escalates. I'd rather escalate than
  serve confidently-stale money data.
- **Deferred for now:** streaming/push freshness (webhooks from owners to invalidate
  cache) — polling with short TTL is enough until it isn't; a full policy-as-code
  engine for field scopes (start with a reviewed catalog); and write-back / action
  APIs (the bot stays read-only and escalates actions — deliberately, because a bot
  that can move money is a much bigger safety surface than this exercise warrants).
- **Analytics quality.** I'm treating product-analytics as best-effort colour, never
  as grounds for a factual claim to the customer. If a future use-case needs it to
  be authoritative, that's a promotion to a real owning-service contract, not a
  quiet dependency on a dashboard tool.

## The thread back to Part 1

The same three principles run through both halves: **one source of truth per fact**
(approved content / owning service, never a scraped side-channel), **the
safe/restricted split enforced at the boundary and again at egress**, and **fail
closed — degrade, escalate, or refuse rather than guess or leak.** Part 1 makes
those decisions over local fixtures; Part 2 is what it takes to make the same
decisions hold when the data is live, owned by other teams, and regulated.
