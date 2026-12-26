---
title: Strangler fig migration pattern
group: 13 · Architecture patterns
order: 256
---
# Strangler fig migration pattern

## Definition
The strangler fig pattern migrates a legacy system incrementally: place a façade/proxy in front of the old system, route a slice of functionality to the new implementation, verify, and repeat until the legacy system handles nothing and can be switched off — named for the fig that grows around a host tree. It contrasts with big-bang rewrite/replacement, whose risk concentrates at cutover after months of parallel development. Strangler migration keeps the business running on the old system while value and learning accrue slice by slice, with rollback per slice rather than per programme.

## Intuition
Rewrites fail because requirements hide in the old system's behaviour, discovered only when the new one disagrees in production. Strangling converts that discovery into small, reversible steps: each routed slice proves equivalence against real traffic before the next slice moves. The façade is the control point — routing rules decide old versus new per endpoint, tenant, or percentage — making migration a dial instead of a cliff.

## Diagram

```
[Traffic] --> [Facade/router] --> [Legacy system]
                    |  slice by slice: 1% -> 10% -> 100%
                    +----------> [New system] --> [Delete legacy]
```

## How it works / Formal theory
**Mechanics.** (1) Façade: reverse proxy/API gateway in front of legacy, initially routing everything to legacy (proves the façade itself is safe). (2) Slice selection: start with low-risk, high-learning functionality — read-only endpoints, a single tenant cohort, a bounded subdomain — not the transactional core. (3) Build new implementation behind the same interface (anti-corruption layer translating legacy models where needed). (4) Verify: shadow traffic (mirror requests to new system, compare responses without serving them), contract tests, data reconciliation reports. (5) Shift traffic gradually (1% → 10% → 100% for the slice) with instant route-back. (6) Data migration is the hard part: dual-write with reconciliation, change-data-capture from legacy DB to new store, or new system reading legacy data via ACL until ownership transfers slice by slice. Each slice transfers data ownership explicitly; shared-database limbo must be temporary and tracked. (7) Decommission: remove legacy paths, then the legacy system, then the façade rules — migration is done when old code is deleted, not when new code launches.

**Branch-by-abstraction** is the in-codebase cousin: introduce an abstraction over the component being replaced, implement new behind it, flip, delete old. **Parallel run** suits financial correctness: both systems compute, outputs compared, discrepancies investigated before authority transfers.

**Governance.** A migration backlog ordered by risk/value, freeze on legacy feature development (new features land in new system or behind façade), and metrics: percentage of traffic/functionality migrated, legacy change rate, reconciliation discrepancy rate. Without a freeze and deletion discipline, strangling stalls at 70% forever — the most expensive outcome, running two systems indefinitely.

## Worked example
Hypothetical: a monolithic insurance claims system, 15 years old, must move to a new platform over 18 months without stopping claims processing. Façade routes by endpoint and tenant. Slice 1: document retrieval (read-only, 30% of traffic) to new service with shadow comparison for 2 weeks — discrepancy rate 0.02%, investigated to a legacy timezone bug the new system must replicate. Slice 2: claim intake for one region (5% of volume), CDC syncing claim data back to legacy for downstream legacy reporting. Subsequent slices: assessment, payments (parallel-run with reconciliation to the cent for one quarter before authority transfer). Feature freeze on legacy from month 3; new features only in new platform, pulling migration forward. Month 16: legacy handles 2% residual traffic; month 18: switched off, façade rules removed, two databases retired. Each step reversible by routing change; no big-bang weekend.

## Comparisons & trade-offs
| Strategy | Risk profile | Time to value | Rollback | Fits |
|---|---|---|---|---|
| Big-bang rewrite | Concentrated at cutover | End only | Painful/none | Small systems, forced deadlines |
| Strangler fig | Spread per slice | Each slice | Per-slice routing | Large legacy, must keep running |
| Branch by abstraction | Spread per component | Each component | Flag flip | In-codebase replacement |
| Parallel run | Low; discrepancy-driven | After reconciliation | Keep legacy authoritative | Financial correctness-critical |
| Lift-and-shift rehost | Low change, low gain | Immediate infra move | Rehost back | Datacentre exit, not modernisation |

## Failure modes & traps
- **Starting with the hardest transactional core** instead of a low-risk slice that proves the façade and verification machinery.
- **No feature freeze on legacy**, so the target keeps moving and migration never converges.
- **Dual-write without reconciliation**, silently diverging data stores.
- **Façade becoming permanent architecture** with routing rules nobody dares clean up.
- **Skipping shadow/parallel verification**, discovering behavioural differences from user complaints.
- **Declaring victory at new-system launch** while legacy still handles 40% and deletion never happens.

## Interview follow-ups
**Q: How do you choose the first slice?** A: Low risk, real traffic, bounded data ownership — read-heavy endpoints or one tenant/region. It must prove façade, verification, and rollback machinery before transactional slices depend on them.

**Q: Data migration strategy per slice?** A: Transfer ownership slice by slice: CDC or dual-write with reconciliation during transition, anti-corruption layer for model translation, explicit cutover of write authority, then stop syncing.

**Q: How do you verify equivalence?** A: Shadow traffic with response comparison, contract tests, parallel-run reconciliation for financial paths, and gradual traffic shift with golden-signal monitoring and instant route-back.

**Q: What stops strangling stalling at 70%?** A: Legacy feature freeze, migration metrics reviewed like product metrics, deletion milestones, and executive ownership of decommissioning — running two systems is the expensive failure mode.

**Q: Strangler versus rewrite for a small system?** A: If the system is small, well-understood, and cutover risk is bounded, rewrite can be faster. Strangler overhead pays when the system is large, behaviour-rich, and cannot stop.

## Cheat sheet
- Façade first (route all to legacy), then slice-by-slice: shadow, verify, shift %, route-back ready.
- Start read-only/low-risk; transactional core last with parallel-run reconciliation.
- Data ownership transfers per slice via CDC/dual-write + reconciliation; ACL for model translation.
- Legacy feature freeze + deletion milestones, or migration stalls at 70%.
- Done = legacy switched off and façade rules removed, not new system launched.
