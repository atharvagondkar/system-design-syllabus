---
title: 'LLM budget reservation and settlement: TPM admission when output tokens are unknown, and bounding the overspend window'
group: 17 · Latest AI systems design
order: 500
---
# LLM budget reservation and settlement: TPM admission when output tokens are unknown, and bounding the overspend window

> 17.6 AI telemetry & observability

## Definition

LLM budget reservation and settlement is the discipline of handling TPM admission when output tokens are unknown, bounding the overspend window as one designed system rather than as emergent behaviour of a model, a protocol or a vendor default. Reserve estimated budget at admission, settle on actuals; completion/reasoning tokens unknown up front so TPM/budget checks are approximate — bound overspend under concurrency, hierarchical budgets org→unit→app→agent→user with fail-closed enforcement and shared per-run budget across sub-agents. The definition matters because each noun in the title is a place where production systems quietly fail: unnamed, it is unowned; unowned, it is unmeasured; unmeasured, it is discovered by users.

## Intuition

The moving parts are TPM admission when output tokens are unknown, bounding the overspend window; the design question is how they compose under failure, cost pressure and adversarial input, not whether each works in isolation.  The intuition to carry into interviews and design reviews is that the mechanism is the easy part. What separates a demo from a product is everything around it: who is allowed, what is verified, what it costs when it fails, and how you know. As a system designer your artefact is a bounded design: name the consistency, latency and cost envelopes, what fails closed versus degrades, and how state is reconciled after partial failure at ten times today's volume.

## How it works / Formal framework

Decompose the design into components that can each be specified, tested and rolled back independently, then compose them behind explicit gates. Concretely, design and test each component on its own terms:

- **TPM admission when output tokens are unknown.** Specify its inputs, outputs, owner and failure signal; if it cannot fail independently in a test, it is not yet designed.
- **Bounding the overspend window.** Define the negative cases first — denied, expired, duplicated, stale — because the happy path is the least informative test you will run.

The quantitative spine of the decision is:

$$\text{overspend bound}\le\sum_{\text{in-flight}}(\text{reserved}-\text{actual})^{+}\quad\text{with fail-closed admission}$$

Because output tokens are unknown at admission, enforcement is reservation plus settlement; the design goal is a bounded, auditable overspend window, not exact pre-pricing. Report these by segment and by hard slice, never only as a global average, and pair every headline metric with a guardrail that can stop a rollout. Version the whole unit — prompt, model, tools, policies, schemas and data — so any production outcome maps to exactly one deployable configuration, and keep a rollback that has itself been rehearsed.

## Diagram

```text
LLM budget reservation and settlement
        |
        v
TPM admission when output tokens are unknown
        |
        v
Bounding the overspend window
        |
        +-- guardrail breach --> stop, escalate, roll back
        +-- verified ---------> ship / proceed, with audit trail
```

## Worked example

Hypothetical worked example (illustrative numbers only). A team pilots LLM budget reservation and settlement on 40 representative cases sampled from real traffic, stratified to include the hard slices named above rather than only routine ones. The baseline handles 28 cleanly; 12 cases (30%) expose the failure this lesson targets — the ones a demo set would have excluded. Applying the design end to end (not just the headline mechanism, but its gates, audit and fallback) resolves most of those 12 while adding measurable overhead per case, which the team prices explicitly against the cost of one failure reaching a user. The decision rule is pre-committed: ship only if the hard-slice success rate clears its bar with no guardrail breach, expand only if the unit economics hold at the next volume tier, and roll back on the named trigger rather than debating vibes after launch. Notice what the example is really testing: not whether the mechanism can work once, but whether its failure behaviour, evidence trail and cost stay acceptable when the awkward 30% arrives — because in production it always does.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Post-hoc reporting only | Zero latency | Overspend discovered on invoice | Low-risk internal tools |
| Hard pre-check on estimate | Simple | Rejects legitimate long outputs; estimate error becomes user error | Strict caps, short outputs |
| Reserve-and-settle ledger | Bounded overspend, auditable | Ledger complexity, reconciliation work | Multi-tenant gateways |

The trade-off is never mechanism versus mechanism in the abstract; it is total cost of ownership — build, operate, evaluate, govern, and explain to a customer or regulator — against measured outcome in the segment you actually serve. The baseline row is not a straw man: if you cannot beat it on the hard slices with the guardrails intact, the honest answer is to ship the baseline and spend the complexity budget elsewhere.

## Failure modes & traps

Treating a TPM check as a budget guarantee — rate limits and spend limits are different controls. Letting sub-agents each hold a full budget so the run total is the sum of every child's cap. A further trap is sequencing: building the visible mechanism before the measurement that would tell you whether it works, so early wins are anecdotes and later regressions are undetectable. Finally, beware scope creep by analogy — a pattern that earned its complexity in one segment gets copied to segments where the baseline was already sufficient, and the organisation pays platform costs for prototype-sized problems.

## Interview follow-ups

**1. What is the single metric you would report weekly for lLM budget reservation and settlement, and what guardrail triggers rollback?**
Anchor on outcome success per unit cost. Pre-commit the guardrail threshold before launch; a metric without a rollback trigger is reporting, not control.

**2. Where does this break first at ten times the volume, cost pressure or adversarial attention?**
Re-run the arithmetic in the formal framework with the binding constraint named — tokens, branching, concurrency, review capacity or credential scope — and fund the first mitigation before it binds.

**3. How do you evaluate quality before launch: what does the golden set look like?**
Stratified real cases including the hard and negative slices, human-labelled against a binary rubric, per-slice ship bars, and regression in CI whenever prompts, schemas, policies or models change.

**4. What would you deliberately not build in v1, and what evidence changes your mind?**
Cut to the wedge that proves the core hypothesis against the simplest baseline; name the falsifying evidence, the decision date and the owner in advance.

## Mastery check

- Explain lLM budget reservation and settlement from first principles, including where the baseline wins.
- Build the smallest end-to-end version with gates, audit and a rehearsed rollback.
- Re-derive the worked-example arithmetic on your own numbers and state your ship / kill thresholds.
- Name the top three failure modes, their detection signals and their containment.
- Defend the design against the strongest alternative in the comparison table, by segment.

## Sources

- Ashish Sahu seed, 2026-12-28, https://lnkd.in/p/dGgTHU5K
- Creator posts above are starting points, not authority: re-verify fast-changing protocol, vendor and pricing claims against primary documentation, and treat reported numbers as author claims until replicated.
