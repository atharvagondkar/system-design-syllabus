---
title: 'Harness vs control tower: fleet governance, evidence chain and kill switches above per-run harnesses'
group: 17 · Latest AI systems design
order: 506
---
# Harness vs control tower: fleet governance, evidence chain and kill switches above per-run harnesses

> 17.3 Agent harness, context & memory engineering

## Definition

Harness vs control tower is the discipline of handling per-run harness, fleet registry, evidence chain, review queues as one designed system rather than as emergent behaviour of a model, a protocol or a vendor default. Harness = one agent/one run (identity, governed tools, budgets, checkpoints, traces); control tower = fleet over time (registry/admission, risk policy, deployment gates, review queues, cost oversight, kill switches, audit). The definition matters because each noun in the title is a place where production systems quietly fail: unnamed, it is unowned; unowned, it is unmeasured; unmeasured, it is discovered by users.

## Intuition

The moving parts are per-run harness, fleet registry, evidence chain, review queues; the design question is how they compose under failure, cost pressure and adversarial input, not whether each works in isolation. Policy central, enforcement in-run with cached-policy outage rules by risk class; evidence chain Intent->Authority->Decision->Action->Outcome->Value reconstructable months later; segregation of duties, autonomy downgrade, shadow-agent rejection. Distinct from enterprise control/data/feedback planes (gateway/policy caching/residency) and agent registry lifecycle (versioning/canary/rollback) in 2026-12-29 payload. The intuition to carry into interviews and design reviews is that the mechanism is the easy part. What separates a demo from a product is everything around it: who is allowed, what is verified, what it costs when it fails, and how you know. As a system designer your artefact is a bounded design: name the consistency, latency and cost envelopes, what fails closed versus degrades, and how state is reconciled after partial failure at ten times today's volume.

## How it works / Formal framework

Decompose the design into components that can each be specified, tested and rolled back independently, then compose them behind explicit gates. Concretely, design and test each component on its own terms:

- **Per-run harness.** Specify its inputs, outputs, owner and failure signal; if it cannot fail independently in a test, it is not yet designed.
- **Fleet registry.** Define the negative cases first — denied, expired, duplicated, stale — because the happy path is the least informative test you will run.
- **Evidence chain.** Version it with the rest of the deployable unit so a production outcome maps to exactly one configuration, and rehearse its rollback.
- **Review queues.** Instrument it before launch: volume, latency, cost and error taxonomy, sliced by segment, with an alert a named human owns.
- **Kill switches.** Bound it explicitly — scope, budget, time and blast radius — and make the bound fail closed rather than degrade silently.

The quantitative spine of the decision is:

$$\text{placement score}=f(\text{owner},\text{change cadence},\text{testability},\text{blast radius})\qquad\text{hard limits}\in\text{code, never prompt}$$

Where a capability lives determines who can change it, how it is tested and what breaks when it is wrong; deterministic enforcement belongs in code, judgement in the model. Report these by segment and by hard slice, never only as a global average, and pair every headline metric with a guardrail that can stop a rollout. Version the whole unit — prompt, model, tools, policies, schemas and data — so any production outcome maps to exactly one deployable configuration, and keep a rollback that has itself been rehearsed.

## Diagram

```text
Harness vs control tower
        |
        v
Per-run harness
        |
        v
Fleet registry
        |
        v
Evidence chain
        |
        v
Review queues
        |
        +-- guardrail breach --> stop, escalate, roll back
        +-- verified ---------> ship / proceed, with audit trail
```

## Worked example

Hypothetical worked example (illustrative numbers only). A team pilots Harness vs control tower on 82 representative cases sampled from real traffic, stratified to include the hard slices named above rather than only routine ones. The baseline handles 69 cleanly; 13 cases (16%) expose the failure this lesson targets — the ones a demo set would have excluded. Applying the design end to end (not just the headline mechanism, but its gates, audit and fallback) resolves most of those 13 while adding measurable overhead per case, which the team prices explicitly against the cost of one failure reaching a user. The decision rule is pre-committed: ship only if the hard-slice success rate clears its bar with no guardrail breach, expand only if the unit economics hold at the next volume tier, and roll back on the named trigger rather than debating vibes after launch. Notice what the example is really testing: not whether the mechanism can work once, but whether its failure behaviour, evidence trail and cost stay acceptable when the awkward 16% arrives — because in production it always does.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Prompt-only fix | Fastest to write | Advisory, talkable-around | Prototypes with no side effects |
| Placed by class (memory/skill/protocol/rule/tool) | Versioned, testable, bounded blast radius | Placement discipline to maintain | Production agents |
| Fine-tune it in | Stable high-volume behaviour | Retraining/versioning cost | Measured, stable behaviour |

The trade-off is never mechanism versus mechanism in the abstract; it is total cost of ownership — build, operate, evaluate, govern, and explain to a customer or regulator — against measured outcome in the segment you actually serve. The baseline row is not a straw man: if you cannot beat it on the hard slices with the guardrails intact, the honest answer is to ship the baseline and spend the complexity budget elsewhere.

## Failure modes & traps

Putting hard limits in the system prompt and calling it a guardrail. Loading every skill and memory every turn, then blaming the model for context rot. A further trap is sequencing: building the visible mechanism before the measurement that would tell you whether it works, so early wins are anecdotes and later regressions are undetectable. Finally, beware scope creep by analogy — a pattern that earned its complexity in one segment gets copied to segments where the baseline was already sufficient, and the organisation pays platform costs for prototype-sized problems.

## Interview follow-ups

**1. What is the single metric you would report weekly for harness vs control tower, and what guardrail triggers rollback?**
Anchor on outcome success per unit cost. Pre-commit the guardrail threshold before launch; a metric without a rollback trigger is reporting, not control.

**2. Where does this break first at ten times the volume, cost pressure or adversarial attention?**
Re-run the arithmetic in the formal framework with the binding constraint named — tokens, branching, concurrency, review capacity or credential scope — and fund the first mitigation before it binds.

**3. How do you evaluate quality before launch: what does the golden set look like?**
Stratified real cases including the hard and negative slices, human-labelled against a binary rubric, per-slice ship bars, and regression in CI whenever prompts, schemas, policies or models change.

**4. What would you deliberately not build in v1, and what evidence changes your mind?**
Cut to the wedge that proves the core hypothesis against the simplest baseline; name the falsifying evidence, the decision date and the owner in advance.

## Mastery check

- Explain harness vs control tower from first principles, including where the baseline wins.
- Build the smallest end-to-end version with gates, audit and a rehearsed rollback.
- Re-derive the worked-example arithmetic on your own numbers and state your ship / kill thresholds.
- Name the top three failure modes, their detection signals and their containment.
- Defend the design against the strongest alternative in the comparison table, by segment.

## Sources

- indu madan https://www.linkedin.com/posts/indu-madan-7843701b_medium-activity-7502958576496406529-vTQt
- Mark E. S. Bernard https://www.linkedin.com/posts/markesbernard_this-is-a-strong-technical-view-of-the-agentic-activity-7511669922507186176-j2hn
- Creator posts above are starting points, not authority: re-verify fast-changing protocol, vendor and pricing claims against primary documentation, and treat reported numbers as author claims until replicated.
