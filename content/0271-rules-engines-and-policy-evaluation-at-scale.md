---
title: Rules engines and policy evaluation at scale
group: 13 · Architecture patterns
order: 271
---
# Rules engines and policy evaluation at scale

> 13.2 Tenancy, regions & platforms · Priority P2

## Definition

A rules engine evaluates declarative business or policy rules — pricing, eligibility, fraud checks, access control, content moderation — separately from application code, so rules can change, version, and be audited without redeploying services. Policy evaluation at scale adds the hard parts: evaluating thousands of rules per request within milliseconds, distributing rule updates to a fleet consistently, and recording exactly which rule version produced each decision. Examples span Drools/RETE engines, Open Policy Agent (OPA/Rego), AWS Verified Permissions/Cedar, and home-grown decision tables.

## Intuition

Hard-coded `if` chains bury business policy in code reviews and release trains. A rules engine treats policy as data: authored by product, risk, or compliance teams, tested like code, rolled out like configuration. The intuition to convey is separation of *mechanism* (fast, correct evaluation) from *policy* (frequently changing, human-owned rules) — with auditability as a first-class output, because "why was this loan declined?" must have a reproducible answer.

## Diagram

```
[Input facts] --> [Evaluator: compiled rule bundle vN] --> [Decision]
   bundle distributed to sidecars; log bundle version per decision
```

## How it works / Formal theory

Evaluation strategies differ by rule shape. **Decision tables / first-match lists** suit pricing tiers and eligibility: ordered rows, first match wins. **RETE networks** (Drools) compile many pattern-matching rules over facts into a shared discrimination network, so adding a fact incrementally updates partial matches instead of re-scanning all rules — cost scales with changes, not rule count. **Policy languages** (Rego, Cedar) evaluate authorisation queries against data, optimised for deny-by-default and formal analysability; Cedar policies can be machine-checked for properties like "no policy grants public access". At serving scale the pattern is: compile rules into an immutable bundle, distribute to sidecars/embedded evaluators, evaluate locally in-process to avoid a network hop:

```
decision = evaluate(bundle_version, input_facts)   # pure function
latency budget: p99 evaluation < 1-5 ms in-process for request-path use
audit record = {input_hash, bundle_version, matched_rules, decision, ts}
rollout: bundle v42 -> 1% shadow -> compare vs v41 -> ramp -> full
```

Indexing matters: rules keyed by tenant, product, or geography are pre-filtered so a request evaluates only the relevant subset; naive O(rules × facts) evaluation collapses at 10k rules. Caching decisions is dangerous when inputs include time or balances; cache compiled bundles, not outcomes, unless inputs are fully captured in the key.

## Worked example

Hypothetical: a payments platform screens each transaction against 4,000 fraud and compliance rules at 5,000 TPS with a 20 ms screening budget. In-process evaluation with rules indexed by country and payment method reduces candidates to ~120 rules per transaction; compiled decision trees evaluate them in ~0.4 ms p99. Rule bundles ship every few minutes from a policy service; each evaluator reports its bundle version, and every decision logs version + matched rule IDs. A new rule blocking a BIN range is first shadow-evaluated: it would have declined 0.8% of traffic, of which manual review estimates 90% legitimate — the rule is narrowed before enforcement. Without shadowing, that false-positive rate would have cost, hypothetically, 40 declined good transactions per second at peak.

## Comparisons & trade-offs

| Approach | Expressiveness | Latency | Auditability | Best for |
| --- | --- | --- | --- | --- |
| Hard-coded logic | Full | Fastest | Code history only | Stable, engineering-owned logic |
| Decision tables | Low–medium | Very fast | Excellent | Pricing, eligibility tiers |
| RETE engine (Drools) | High | Fast, incremental | Good | Complex fact-pattern rules |
| Policy language (OPA/Cedar) | High, analysable | Fast in-process | Excellent | AuthZ, compliance guardrails |
| ML model scoring | Learned | ms–10s of ms | Weak | Fraud/risk ranking, not hard rules |

Rules and ML compose: models score, rules enforce hard constraints and explainable cut-offs.

## Failure modes & traps

- **Rule conflicts and shadowing**: two rules match with opposite outcomes; undefined precedence makes behaviour order-dependent. Define conflict resolution (deny-overrides, priority, specificity) explicitly.
- **Unbounded evaluation**: regex-heavy or cross-product rules blow the latency budget; enforce compile-time limits and per-evaluation timeouts with a safe default.
- **Stale bundles**: evaluators running mixed versions during rollout produce inconsistent decisions; version-stamp every decision and bound staleness.
- **No shadow mode**: a bad rule enforced instantly at full traffic is an outage you authored in a UI. Shadow, canary, and one-click rollback are mandatory.
- **Audit gaps**: logging the decision without input snapshot and bundle version makes disputes and regulator queries unanswerable.
- **Rules as a shadow codebase**: thousands of unowned, untested rules nobody dares delete; ownership, tests, and expiry reviews apply to policy too.
- Default-allow on evaluator failure for security policy; fail-closed vs fail-open must be a deliberate per-policy choice.

## Interview follow-ups

**Q: Where does evaluation run — central service or sidecar?** A: Sidecar/embedded for request-path latency and availability; central service adds a hop and a dependency. Centralise authoring and distribution, decentralise evaluation.
**Q: How do you prove why a decision happened six months ago?** A: Immutable bundle versions retained, decision log with input hash/snapshot, matched rules, and evaluator version; replay reproduces the outcome.
**Q: Rules vs ML for fraud?** A: ML ranks risk; rules enforce non-negotiables (sanctions, velocity caps) and provide explainable declines. Feed rule outcomes back as labels/features.
**Q: A rule change must take effect in 60 seconds globally. How?** A: Push-based bundle distribution with version acknowledgements, staleness alarms, and emergency deny-list channel separate from normal rollout.
**Q: Testing strategy?** A: Unit tests per rule, golden decision suites run against every bundle, shadow comparison in production, and property checks (no allow without MFA) where the language supports them.

## Deep dive — derivations, edge cases and decision rules

Evaluation cost is governed by selectivity. If a bundle holds $R$ rules and an index on tenant, geography, or product admits a fraction $\sigma$ of them as candidates, per-request cost is roughly $\sigma R$ rule checks rather than $R$, and each check costs $c$ for pattern matching plus fact access. The design goal is to make $\sigma R c$ fit the latency budget at p99, not on average, because candidate sets are largest exactly for the biggest tenants and broadest geographies. RETE-style networks change the constant by sharing partial matches across rules, so incremental cost tracks changed facts; decision trees change the shape, evaluating a compiled path of depth near $\log_2 R$ when rules partition the input space cleanly, at the price of recompilation whenever rules change.

$$T_{\text{eval}} \approx \sigma R c, \qquad \text{false declines/sec} = \lambda \cdot \text{FPR}, \qquad \text{staleness window} = \frac{\text{bundle size}}{\text{distribution bandwidth}} + \text{poll interval}$$

The economics of a bad rule are equally derivable. At request rate $\lambda$, a rule with false-positive rate $\phi$ blocks $\lambda\phi$ good requests per second, and if each blocked request carries margin $v$, the burn rate is $\lambda\phi v$ per second until rollback. That number, computed during shadow evaluation, should decide rollout speed: a rule whose shadow burn exceeds the fraud it prevents never ships, however principled it sounds. Bundle distribution adds a consistency window during which evaluators disagree; decisions in that window are individually explainable by version stamp but collectively inconsistent, which matters when two evaluators judge two halves of one transaction.

**Second hypothetical example.** Imagine, hypothetically, an insurance eligibility service evaluating 800 rules at 12,000 requests per second with a 10 ms budget. Indexing by state and product line gives $\sigma \approx 0.05$, so about 40 candidate rules per request; at $c \approx 20$ microseconds per check, evaluation takes roughly 0.8 ms, leaving ample headroom. Sensitivity check: if rule count doubles to 1,600 through acquisition of another insurer's book while selectivity stays fixed, candidates rise to 80 and evaluation to about 1.6 ms — still safe. But if a new cross-state product halves selectivity discipline so $\sigma$ rises to $0.2$, candidates jump to 320 and evaluation reaches 6.4 ms, close to budget once fact-fetching is included; indexing quality, not raw rule count, is the fragile term. A shadow rule blocking an extra 0.3% of applicants at this rate declines 36 people per second, which is the number that should appear in the rollout review.

Edge cases beyond the standard list include time-of-check staleness, where facts such as account balance are fetched before evaluation but change before the decision is acted on, making a correct evaluation produce a wrong outcome. Rule authoring is a privilege-escalation surface: whoever can publish a bundle can allow anything, so authoring, approval, and deployment need separation of duties like production code. Explanations leak information — telling a fraudster exactly which velocity rule fired teaches evasion, so reason codes need granularity tiers for customers versus investigators. Decimal and timezone semantics quietly corrupt rules: amounts compared as floats, effective dates evaluated in server time instead of customer time. Rollback can fail when a new bundle expects a fact schema that older evaluators do not supply, so bundles and fact schemas must version together. Finally, decision caches keyed without tenant ID serve one tenant's outcome to another, a cross-tenant leak hiding inside a performance optimisation.

Decision rules: if $\sigma R c$ exceeds a third of the latency budget at p99, then improve indexing or compile to trees before adding rules, because tail latency is where policy systems die. If shadow evaluation shows false-positive burn above prevented loss, then narrow or reject the rule regardless of intent, because the arithmetic outranks the narrative. If a decision must be reproducible for regulators, then log bundle version, fact snapshot hash, and matched rules for every outcome, because reconstruction from memory is not audit. If evaluator failure would default to allow on a security policy, then fail closed and page, because an outage is recoverable and a silent bypass may not be.

### Sources
- [Open Policy Agent documentation](https://www.openpolicyagent.org/docs/latest/)
- [Cedar policy language documentation](https://docs.cedarpolicy.com/)

## Cheat sheet

- Policy as versioned data; mechanism in code; decisions logged with bundle version + matched rules.
- Index/filter rules before evaluating; compile to trees/RETE; evaluate in-process for <5 ms.
- Shadow → canary → enforce; instant rollback; staleness bounds on evaluators.
- Explicit conflict semantics: deny-overrides or priority, never accidental order.
- Fail-open vs fail-closed is a per-policy decision, stated in advance.
- Rules for hard constraints and explainability; ML for ranking; compose both.
