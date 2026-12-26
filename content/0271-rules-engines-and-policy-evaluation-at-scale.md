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

## Cheat sheet

- Policy as versioned data; mechanism in code; decisions logged with bundle version + matched rules.
- Index/filter rules before evaluating; compile to trees/RETE; evaluate in-process for <5 ms.
- Shadow → canary → enforce; instant rollback; staleness bounds on evaluators.
- Explicit conflict semantics: deny-overrides or priority, never accidental order.
- Fail-open vs fail-closed is a per-policy decision, stated in advance.
- Rules for hard constraints and explainability; ML for ranking; compose both.
