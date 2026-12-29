---
title: 'Design a cost-bounded agent execution plane: deterministic prefetch, structured retry state and per-step two-call budget admission (AWS/GCP/Azure)'
group: 17 · Latest AI systems design
order: 527
---
# Design a cost-bounded agent execution plane: deterministic prefetch, structured retry state and per-step two-call budget admission (AWS/GCP/Azure)

> Agent token cost · System Design

## Definition

A cost-bounded agent execution plane is the runtime architecture that makes per-task agent cost an admitted, bounded quantity instead of a runtime surprise. It has four load-bearing parts: a deterministic prefetch service that injects known-in-advance context before the first model call, deleting discovery tool steps; separate transcript and structured-state planes, so retries and resumes read minimum-facts state rather than replaying history; budget admission that prices every tool step as two model calls at current context length and reserves that amount against the task's ceiling before executing it; and flat-retry workers with idempotency, attempt budgets and designed ceiling-hit behaviour. Budgets are enforced in orchestration code, never in prompts — the model cannot see the ledger.

> Evidence note: seed post by Olivier St-Amand, 2026-12-28 (verified by parent); its figures — up to 85% fewer tokens, QA loop 145K to 22K, −80% single-pass — are author-reported, unverified. This design is the system-level enforcement of the seed's workload-level audit; hypothetical numbers labelled.

## Intuition

Agent cost is determined at runtime: the model decides how many steps to take, retries multiply them, and each step resends a growing transcript, so p99 task cost can dwarf the median while every individual call looks reasonable. Post-hoc billing alerts discover this after the money is spent. The execution plane inverts the flow: nothing runs unless its estimated cost fits the remaining budget, known context never costs a discovery step, and a retry never costs more than the attempt before it. The ceiling then holds by construction, and the interesting design questions move to where they belong — estimate calibration, ceiling-hit behaviour, and fairness between tenants sharing model capacity.

## How it works / Formal framework

- **Prefetch/context-injection service.** Parallel deterministic fetches (account, order, permissions, config) under ACL checks and freshness/TTL contracts, distilled and injected before call one. Model-directed tools remain only for genuinely discovered context. Prefetch failure degrades by task class: budgeted discovery fallback, stale-within-TTL where the contract permits, or asynchronous queueing — never unchecked or cross-tenant injection.
- **Two state planes.** The transcript is append-only audit storage: full messages and tool payloads for replay, debugging and compliance. Structured state is the operational plane: goal, minimum facts, evidence references, side-effect receipts, idempotency keys, attempt count and the budget ledger, in a transactional store keyed by task. Stateless workers checkpoint and resume from state; a crash or retry never re-pays history.
- **Per-step two-call budget admission.** Before a tool step executes, admission estimates its cost — decide leg plus interpret leg at current context length, expected result size, cache-read versus uncached split, plus tool cost — reserves it against the task ceiling, then settles actuals and releases the difference. Estimates use a conservative quantile per task class, calibrated from telemetry, so estimation error changes how much work fits, never whether the ceiling holds. Step-count, wall-clock and token ceilings sit alongside the currency ceiling.
- **Flat-retry workers.** Transient failures retry from structured state with backoff, jitter and idempotency keys, consuming a bounded attempt budget that is itself admitted against the ceiling. Malformed output is prevented with structured outputs; tool misuse escalates to a stronger model, then a human queue. Circuit breakers per tool and tenant stop a failing dependency converting every task into maximum retry spend.
- **Ceiling-hit behaviour by design.** At the ceiling: a labelled partial result stating what completed and what did not, asynchronous completion in a cheaper batch tier where the tenant allows, or human escalation — chosen per task class in advance. Never partial for ACL, money or eligibility checks; those fail closed. Per-tenant quotas and fair queueing, with interactive and batch traffic in separate queues, stop one runaway tenant starving shared model capacity.
- **Observability.** Steps per task, legs per task, discovery-call rate, retry-cost share, admission-estimate error, ceiling-hit rate and cost per successful task, sliced by tenant and task class. These calibrate estimates, tune the prefetch set (over-fetch waste versus surviving discovery loops) and gate changes on labelled success floors per class, so ceiling enforcement never silently taxes hard tasks.

$$ \text{admit step iff} \quad \text{settled} + \text{reserved} + \widehat{\text{cost}}(\text{2 legs at current context}) \;\le\; \text{task ceiling} $$

## Diagram

```text
Ingress (tenant, task class, ceiling)
    |
    v
Prefetch service --ACL/freshness--> inject known context
    |                                     |
    v                                     v
Structured state store <----> stateless agent workers
(goal, facts, receipts,        |  each tool step:
 ledger, attempts)             v
                        Budget admission: price 2 legs
                        at current context, reserve/settle
                               |
              +----------------+----------------+
              | fits                           | would breach ceiling
              v                                v
        governed tool adapters        labelled partial / async batch
        (distil result, idempotency)  / human escalation (fail closed
              |                        for ACL/money/eligibility)
              v
        flat retry from state (bounded attempts, circuit breakers)
Transcript -> append-only audit storage (never replayed for retry)
Telemetry: legs/task, discovery rate, retry share, ceiling hits, $/success
```

## Worked example

Hypothetical numbers, labelled as such: a support-resolution task class carries a $0.20 ceiling across 10,000 tasks a day. Prefetch injects account, order and policy context before call one; admission prices each tool step at two legs at the current context and reserves against the ledger. A typical task takes five admitted steps plus one flat retry and settles at $0.13. A pathological task whose discovery loop wants a ninth step is refused admission at $0.19 and returns a labelled partial result listing completed checks, instead of silently spending $0.60. Hypothetical fleet effect: ceiling-hit rate 1.5%, p99 task cost pinned at the ceiling rather than ten times the median, success rate within its labelled floor. The numbers are invented to show the mechanism; the seed's percentages are author-reported, unverified.

## Comparisons & trade-offs

| Mechanism | Guarantees | Costs / risks |
|---|---|---|
| Budget admission (reserve/settle) | Hard ceiling by construction | Estimate calibration; ledger contention if global |
| Post-hoc billing alerts | Simplicity | Discovers overspend after it happens |
| Fixed step cap only | Simple bound on steps | Ignores transcript length; cost still varies widely |
| Prefetch + inject | No discovery legs; predictable first call | Freshness/ACL contracts; over-fetch waste |
| Flat retry from state | Constant attempt cost | State schema must keep receipts/corrections |
| Transcript-replay retry | Full context preserved | Snowball cost; polluted context |
| Labelled partial at ceiling | Bounded cost, honest output | Product must design partial UX per class |

## Failure modes & traps

- Enforcing the ceiling in the prompt instead of admission control in code.
- Pricing a tool step as one model call, or ignoring transcript growth, so admission under-reserves and the hard ceiling leaks.
- A single global budget lock serialising workers; keep the ledger per task, shard tenant quotas, reconcile asynchronously.
- Silent partial results at the ceiling — or partial safety checks; partial must be labelled, ACL/money/eligibility fail closed.
- Retry storms during a provider outage multiplying load; circuit breakers, bounded attempt budgets and separate retry queues are the containment.
- Prefetch injecting stale or cross-tenant context under source distress to stay available.

## Deployment — AWS / GCP / Azure

- **AWS:** API Gateway and SQS queues (interactive, batch, retry), ECS/EKS or Lambda workers, DynamoDB for structured state and budget ledger, S3 for transcripts, ElastiCache for prefetch caching, CloudWatch alarms on ceiling-hit rate and retry share. Verify current service specifics before committing.
- **GCP:** Cloud Run or GKE workers, Pub/Sub queues, Firestore or Cloud SQL for state and ledger, Cloud Storage for transcripts, Memorystore for prefetch cache, Cloud Monitoring and Trace for legs and admission error. Verify current service specifics before committing.
- **Azure:** Container Apps or AKS workers, Service Bus queues, Cosmos DB or Azure SQL for state and ledger, Blob Storage for transcripts, Azure Cache for Redis, Azure Monitor and Application Insights. Verify current service specifics before committing.
- **Cross-cloud:** the admission-pricing formula, state schema, ceiling policy and eval floors stay portable and identical per cloud; a managed agent runtime must not silently change retry or budget semantics — the ceiling contract is yours, not the platform's.

## Mastery check

- State the admission inequality and explain why estimate error cannot breach the ceiling.
- Specify structured-state contents versus transcript contents for one task class.
- Design ceiling-hit behaviour for a payments-check task and a summarisation task, and justify the difference.
- Explain tenant fairness and retry-storm containment when a model provider degrades.

## Sources

- Olivier St-Amand, 2026-12-28 — https://lnkd.in/p/dQHnbNnY (85%/145K-to-22K/−80% author-reported, unverified)
- Ofek Shaked (slug-derived) — https://www.linkedin.com/posts/ofek-shaked-6371b41b2_llm-agenticai-systemdesign-activity-7491141622387073024-GQ94 (author claims unverified)
- Anthropic, Building Effective AI Agents — https://resources.anthropic.com/hubfs/Building%20Effective%20AI%20Agents-%20Architecture%20Patterns%20and%20Implementation%20Frameworks.pdf
