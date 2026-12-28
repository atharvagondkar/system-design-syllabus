---
title: 'Discovery is not trust: signed Agent Cards, trusted registries, routing injection and behavioural interoperability testing'
group: 17 · Latest AI systems design
order: 491
---
# Discovery is not trust: signed Agent Cards, trusted registries, routing injection and behavioural interoperability testing

> 17.1 Agent protocols: MCP, A2A & interoperability

## Definition

Discovery is not trust is the discipline of handling signed Agent Cards, trusted registries, routing injection, behavioural interoperability testing as one designed system rather than as emergent behaviour of a model, a protocol or a vendor default. Agent Card as claim not credential: JWS-signed cards, well-known URI vs approved registries, authenticated extended cards/selective disclosure, no secrets in cards, card-prose routing injection, scoped time-limited credentials, fast revocation, reputation separate from identity, and behavioural tests (card declares, task proves; discovery/task/pause/opacity/binding checks). The definition matters because each noun in the title is a place where production systems quietly fail: unnamed, it is unowned; unowned, it is unmeasured; unmeasured, it is discovered by users.

## Intuition

The moving parts are signed Agent Cards, trusted registries, routing injection, behavioural interoperability testing; the design question is how they compose under failure, cost pressure and adversarial input, not whether each works in isolation.  The intuition to carry into interviews and design reviews is that the mechanism is the easy part. What separates a demo from a product is everything around it: who is allowed, what is verified, what it costs when it fails, and how you know. As a system designer your artefact is a bounded design: name the consistency, latency and cost envelopes, what fails closed versus degrades, and how state is reconciled after partial failure at ten times today's volume.

## How it works / Formal framework

Decompose the design into components that can each be specified, tested and rolled back independently, then compose them behind explicit gates. Concretely, design and test each component on its own terms:

- **Signed Agent Cards.** Specify its inputs, outputs, owner and failure signal; if it cannot fail independently in a test, it is not yet designed.
- **Trusted registries.** Define the negative cases first — denied, expired, duplicated, stale — because the happy path is the least informative test you will run.
- **Routing injection.** Version it with the rest of the deployable unit so a production outcome maps to exactly one configuration, and rehearse its rollback.
- **Behavioural interoperability testing.** Instrument it before launch: volume, latency, cost and error taxonomy, sliced by segment, with an alert a named human owns.
- **Card declares.** Bound it explicitly — scope, budget, time and blast radius — and make the bound fail closed rather than degrade silently.

The quantitative spine of the decision is:

$$\text{effective authority}=\text{grant}\cap\text{scope}\cap\text{validity window}\cap\text{not-revoked}$$

Authority is an intersection, re-evaluated at use time: a grant that has expired, exceeded scope, or been revoked authorises nothing, however convincing the original approval looked. Report these by segment and by hard slice, never only as a global average, and pair every headline metric with a guardrail that can stop a rollout. Version the whole unit — prompt, model, tools, policies, schemas and data — so any production outcome maps to exactly one deployable configuration, and keep a rollback that has itself been rehearsed.

## Diagram

```text
Discovery is not trust
        |
        v
Signed Agent Cards
        |
        v
Trusted registries
        |
        v
Routing injection
        |
        v
Behavioural interoperability testing
        |
        +-- guardrail breach --> stop, escalate, roll back
        +-- verified ---------> ship / proceed, with audit trail
```

## Worked example

Hypothetical worked example (illustrative numbers only). A team pilots Discovery is not trust on 77 representative cases sampled from real traffic, stratified to include the hard slices named above rather than only routine ones. The baseline handles 58 cleanly; 19 cases (25%) expose the failure this lesson targets — the ones a demo set would have excluded. Applying the design end to end (not just the headline mechanism, but its gates, audit and fallback) resolves most of those 19 while adding measurable overhead per case, which the team prices explicitly against the cost of one failure reaching a user. The decision rule is pre-committed: ship only if the hard-slice success rate clears its bar with no guardrail breach, expand only if the unit economics hold at the next volume tier, and roll back on the named trigger rather than debating vibes after launch. Notice what the example is really testing: not whether the mechanism can work once, but whether its failure behaviour, evidence trail and cost stay acceptable when the awkward 25% arrives — because in production it always does.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Trust the caller / discovery layer | Fast to ship | Discovery mistaken for permission | Never for writes or regulated data |
| Gate execution only | Stops bad calls | Agent still sees and tries forbidden tools; schema-token waste | Small, trusted tool sets |
| Filter discovery + gate execution + audit | Defence in depth, least privilege | Policy and registry operations to run | Enterprise and multi-tenant agents |

The trade-off is never mechanism versus mechanism in the abstract; it is total cost of ownership — build, operate, evaluate, govern, and explain to a customer or regulator — against measured outcome in the segment you actually serve. The baseline row is not a straw man: if you cannot beat it on the hard slices with the guardrails intact, the honest answer is to ship the baseline and spend the complexity budget elsewhere.

## Failure modes & traps

Long-lived shared credentials in agent context, which turn one prompt injection into standing access. Logging full sensitive payloads into the audit trail and recreating the leak you were preventing. A further trap is sequencing: building the visible mechanism before the measurement that would tell you whether it works, so early wins are anecdotes and later regressions are undetectable. Finally, beware scope creep by analogy — a pattern that earned its complexity in one segment gets copied to segments where the baseline was already sufficient, and the organisation pays platform costs for prototype-sized problems.

## Interview follow-ups

**1. What is the single metric you would report weekly for discovery is not trust, and what guardrail triggers rollback?**
Anchor on outcome success per unit cost. Pre-commit the guardrail threshold before launch; a metric without a rollback trigger is reporting, not control.

**2. Where does this break first at ten times the volume, cost pressure or adversarial attention?**
Re-run the arithmetic in the formal framework with the binding constraint named — tokens, branching, concurrency, review capacity or credential scope — and fund the first mitigation before it binds.

**3. How do you evaluate quality before launch: what does the golden set look like?**
Stratified real cases including the hard and negative slices, human-labelled against a binary rubric, per-slice ship bars, and regression in CI whenever prompts, schemas, policies or models change.

**4. What would you deliberately not build in v1, and what evidence changes your mind?**
Cut to the wedge that proves the core hypothesis against the simplest baseline; name the falsifying evidence, the decision date and the owner in advance.

## Mastery check

- Explain discovery is not trust from first principles, including where the baseline wins.
- Build the smallest end-to-end version with gates, audit and a rehearsed rollback.
- Re-derive the worked-example arithmetic on your own numbers and state your ship / kill thresholds.
- Name the top three failure modes, their detection signals and their containment.
- Defend the design against the strongest alternative in the comparison table, by segment.

## Sources

- Taqdir Singh Bains, https://www.linkedin.com/posts/taqdirsinghbains_artificialintelligence-ai-a1-activity-7500865529331654657-f2_N
- Rishikesh Agrawani, https://www.linkedin.com/posts/rishikesh-agrawani-0358ba119_a2a-agenticai-aiengineering-activity-7470876090706857985-NxAu
- James Harrison, https://www.linkedin.com/pulse/work-still-wire-james-harrison-qkmne
- Creator posts above are starting points, not authority: re-verify fast-changing protocol, vendor and pricing claims against primary documentation, and treat reported numbers as author claims until replicated.
