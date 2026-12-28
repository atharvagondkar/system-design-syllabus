---
title: 'Self-improving harness platform: Propose–Probe–Compose, improvement library, promotion gates and rollback'
group: 17 · Latest AI systems design
order: 499
---
# Self-improving harness platform: Propose–Probe–Compose, improvement library, promotion gates and rollback

> 17.3 Agent harness, context & memory engineering

## Definition

Self-improving harness platform is the discipline of handling Propose–Probe–Compose, improvement library, promotion gates, rollback as one designed system rather than as emergent behaviour of a model, a protocol or a vendor default. Recursive harnessing as a platform: task-level propose/probe/compose over editable components (prompt, guardrails, memory, tool guidance, subagents, skills, scripts, plugins), persistent improvement library with evidence-supported lessons, multi-tenant versioning/provenance, probe fan-out scheduling and budget, drift control, promotion gates and rollback. The definition matters because each noun in the title is a place where production systems quietly fail: unnamed, it is unowned; unowned, it is unmeasured; unmeasured, it is discovered by users.

> Evidence note: parts of the source material for this topic are author-reported, practice-style or commercially interested claims. Treat numbers as claims to re-derive on your own data, and verify protocol or vendor details against primary documentation before relying on them.

## Intuition

The moving parts are Propose–Probe–Compose, improvement library, promotion gates, rollback; the design question is how they compose under failure, cost pressure and adversarial input, not whether each works in isolation.  The intuition to carry into interviews and design reviews is that the mechanism is the easy part. What separates a demo from a product is everything around it: who is allowed, what is verified, what it costs when it fails, and how you know. As a system designer your artefact is a bounded design: name the consistency, latency and cost envelopes, what fails closed versus degrades, and how state is reconciled after partial failure at ten times today's volume.

## How it works / Formal framework

Decompose the design into components that can each be specified, tested and rolled back independently, then compose them behind explicit gates. Concretely, design and test each component on its own terms:

- **Propose–Probe–Compose.** Specify its inputs, outputs, owner and failure signal; if it cannot fail independently in a test, it is not yet designed.
- **Improvement library.** Define the negative cases first — denied, expired, duplicated, stale — because the happy path is the least informative test you will run.
- **Promotion gates.** Version it with the rest of the deployable unit so a production outcome maps to exactly one configuration, and rehearse its rollback.
- **Rollback.** Instrument it before launch: volume, latency, cost and error taxonomy, sliced by segment, with an alert a named human owns.
- **Prompt.** Bound it explicitly — scope, budget, time and blast radius — and make the bound fail closed rather than degrade silently.

The quantitative spine of the decision is:

$$\text{overspend bound}\le\sum_{\text{in-flight}}(\text{reserved}-\text{actual})^{+}\quad\text{with fail-closed admission}$$

Because output tokens are unknown at admission, enforcement is reservation plus settlement; the design goal is a bounded, auditable overspend window, not exact pre-pricing. Report these by segment and by hard slice, never only as a global average, and pair every headline metric with a guardrail that can stop a rollout. Version the whole unit — prompt, model, tools, policies, schemas and data — so any production outcome maps to exactly one deployable configuration, and keep a rollback that has itself been rehearsed.

## Diagram

```text
Self-improving harness platform
        |
        v
Propose–Probe–Compose
        |
        v
Improvement library
        |
        v
Promotion gates
        |
        v
Rollback
        |
        +-- guardrail breach --> stop, escalate, roll back
        +-- verified ---------> ship / proceed, with audit trail
```

## Worked example

Hypothetical worked example (illustrative numbers only). A team pilots Self-improving harness platform on 83 representative cases sampled from real traffic, stratified to include the hard slices named above rather than only routine ones. The baseline handles 74 cleanly; 9 cases (11%) expose the failure this lesson targets — the ones a demo set would have excluded. Applying the design end to end (not just the headline mechanism, but its gates, audit and fallback) resolves most of those 9 while adding measurable overhead per case, which the team prices explicitly against the cost of one failure reaching a user. The decision rule is pre-committed: ship only if the hard-slice success rate clears its bar with no guardrail breach, expand only if the unit economics hold at the next volume tier, and roll back on the named trigger rather than debating vibes after launch. Notice what the example is really testing: not whether the mechanism can work once, but whether its failure behaviour, evidence trail and cost stay acceptable when the awkward 11% arrives — because in production it always does.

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

**1. What is the single metric you would report weekly for self-improving harness platform, and what guardrail triggers rollback?**
Anchor on outcome success per unit cost. Pre-commit the guardrail threshold before launch; a metric without a rollback trigger is reporting, not control.

**2. Where does this break first at ten times the volume, cost pressure or adversarial attention?**
Re-run the arithmetic in the formal framework with the binding constraint named — tokens, branching, concurrency, review capacity or credential scope — and fund the first mitigation before it binds.

**3. How do you evaluate quality before launch: what does the golden set look like?**
Stratified real cases including the hard and negative slices, human-labelled against a binary rubric, per-slice ship bars, and regression in CI whenever prompts, schemas, policies or models change.

**4. What would you deliberately not build in v1, and what evidence changes your mind?**
Cut to the wedge that proves the core hypothesis against the simplest baseline; name the falsifying evidence, the decision date and the owner in advance.

## Mastery check

- Explain self-improving harness platform from first principles, including where the baseline wins.
- Build the smallest end-to-end version with gates, audit and a rehearsed rollback.
- Re-derive the worked-example arithmetic on your own numbers and state your ship / kill thresholds.
- Name the top three failure modes, their detection signals and their containment.
- Defend the design against the strongest alternative in the comparison table, by segment.

## Sources

- Sumanth P seed, 2026-12-26, https://lnkd.in/p/dhwGVMz4
- primary: https://github.com/google-research/harness2 and https://arxiv.org/pdf/2610.14224 (author-reported gains, not independently reproduced)
- Creator posts above are starting points, not authority: re-verify fast-changing protocol, vendor and pricing claims against primary documentation, and treat reported numbers as author claims until replicated.
