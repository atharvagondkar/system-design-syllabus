---
title: 'Prototype-to-production architecture migration: single-user demo to multi-tenant service — auth/ACLs, eval gates, observability, cost ceilings, data isolation'
group: 17 · Latest AI systems design
order: 525
---

# Prototype-to-production architecture migration: single-user demo to multi-tenant service — auth/ACLs, eval gates, observability, cost ceilings, data isolation

> 17.9 Latest AI case playbooks · Agent Engineer course

## Definition

Prototype-to-production architecture migration is the demo-to-tenant jump: a single-user agent prototype becomes a multi-tenant service with identity and per-tenant ACLs enforced at retrieval and tool layers (not prompts), data isolation with tenant keys everywhere, eval gates in CI/CD with canary and rollback triggers, observability across traces, cost and quality per tenant, cost ceilings and abuse controls, and secrets, audit and backup/restore of agent state. The migration plan is strangler steps with backfill and dual-run comparison — not a big-bang rewrite the week before launch. Generic canary/GitOps practice does not cover this jump; the agent-specific work is identity, state and evals.

> Evidence note: Attribution note: *Agent Engineer* is Addy Osmani's personal free open-source (Apache-2.0) 19-lesson course on a Google ADK/Vertex stack (addyosmani.com/agents, github.com/addyosmani/agent-engineer, created 2026-03-19). The author is now a Member of Technical Staff at Anthropic working on Claude Code (ex-Google Cloud AI director) — it is **not an Anthropic course**, and ADK is Google's. The FDE / business-value angle in seed posts is the poster's framing, not the course's: the course targets software engineers building and shipping agents and has no customer-discovery, pilot, adoption or value module. Do not confuse it with Osmani's separate *agent-skills* pack (the other "19"). Seed post exact wording is unverified in public search. Hypothetical numbers labelled.

## Intuition

Prototypes fail in production for architectural, not model, reasons: the demo had one user, so no ACLs; state in memory, so no isolation or recovery; no eval gate, so prompt tweaks ship blind; no cost ceiling, so one tenant's loop is everyone's outage. Each missing piece is invisible in the demo and existential with tenants. The migration discipline is to add the tenant-shaped seams in strangler order — identity and isolation first because retrofitting them touches every query and cache key, then eval gates and observability so changes become safe, then cost/abuse controls — while dual-running old and new paths on sampled traffic to prove equivalence before cutover.

## How it works / Formal framework

- **Identity and ACLs at the data/tool layer.** Authenticate users and tenants; enforce per-tenant ACLs in retrieval filters and tool authorisation, never by asking the model to behave. Approval gates bind to exact action payloads; service accounts are least-privilege per tool.

- **Data isolation everywhere.** Tenant keys on state, caches, vector indexes, traces and logs; cache namespacing includes tenant/ACL scope and corpus/prompt/model versions; deletion and export paths per tenant from the start.

- **Eval gates, canary, rollback.** Labelled eval sets with trajectory scoring gate CI/CD; canary by tenant cohort with automatic rollback on quality, latency or cost regression; prompt/tool/model versions move together and are recorded per trace.

- **Observability per tenant/task.** Traces with cost and latency per tenant and task, quality sampling with operator acceptance/override, alerting on error, cost and override-rate shifts. If you cannot attribute a regression to a tenant, version and path, you cannot operate the service.

- **Cost ceilings and abuse controls.** Per-tenant budgets, rate limits, model routing, fan-out bounds and loop detection. Degradation ladder agreed in advance: shed depth, smaller model, labelled partial answers, async completion.

- **Migration mechanics.** Strangler steps behind a gateway, state backfill with verification, dual-run comparison on sampled traffic, cutover with rollback. Secrets management, audit logs and backup/restore drills for agent state are launch gates, not follow-ups.

$$ \text{production readiness} = \text{identity} + \text{isolation} + \text{eval gates} + \text{observability} + \text{cost ceilings} $$

## Diagram

```text
Prototype (1 user, in-memory state, no gates)
  -> gateway + identity/ACLs -> tenant-keyed state/cache/index
  -> eval-gated CI/CD + canary/rollback
  -> per-tenant traces, cost ceilings, degradation ladder
  dual-run sampled traffic at each strangler step
```

## Worked example

Hypothetical worked example (illustrative only). A support-agent demo delights one design partner; the second tenant arrives with SSO, data-residency and audit requirements. Migration order: gateway with tenant identity, ACL filters pushed into retrieval and tool layers, tenant keys added to state/cache/trace schemas with backfill, eval gate built from the partner's real cases, canary cohort for the new tenant, per-tenant cost ceiling after a looping sub-agent burns a day's budget in an hour during load test. Dual-run on sampled traffic catches a cache-namespacing bug that would have served tenant A's answers to tenant B — the exact class of failure demos never show. Invented scenario; identity/isolation first, eval gates and cost ceilings as launch criteria, is the method.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|

| Strangler migration | Incremental, dual-run proof, rollback | Longer dual-path operation | Live prototype with real users |

| Big-bang rewrite | Clean architecture in one move | Cutover risk; equivalence unproven | Prototype is throwaway, no live data |

| Managed agent platform | Identity/sessions/tracing partly handled | Platform gravity; residency limits | Matching cloud estate, speed |

| Own containers + seams | Full control of tenancy/state | You build the platform pieces | Regulated/multi-cloud tenants |

## Deployment — AWS / GCP / Azure

- **AWS:** ECS/EKS workers, Cognito/IdP identity, DynamoDB tenant-keyed state, ElastiCache namespaced caches, CloudWatch/X-Ray; verify specifics.

- **GCP:** Cloud Run/GKE, Identity Platform, Firestore/Memorystore, Cloud Trace/Monitoring, Agent Runtime where managed fits; verify specifics.

- **Azure:** Container Apps/AKS, Entra ID, Cosmos DB/Redis, Azure Monitor/Application Insights; verify specifics.

- **Cross-cloud:** Tenant-key, ACL, eval-gate and ceiling semantics live in your gateway/service for identical behaviour per cloud.

## Failure modes & traps

- ACLs described in the prompt instead of enforced at retrieval/tool layers.

- Shared caches/indexes without tenant namespacing — cross-tenant answers.

- Shipping prompt/model changes without eval gates or rollback triggers.

- No per-tenant cost ceiling; one looping agent is a platform outage.

- Big-bang cutover with no dual-run equivalence evidence.

## Interview follow-ups

**1. What do you add first?**

Identity and tenant isolation — retrofitting them later touches every query, cache key and trace.

**2. How do eval gates work in CI/CD?**

Labelled sets with trajectory scoring, thresholds per slice, canary cohort, automatic rollback on regression.

**3. Where do cost ceilings live?**

Gateway/runtime per tenant: budgets, rate limits, routing, fan-out bounds, degradation ladder.

**4. How do you prove migration equivalence?**

Dual-run sampled traffic, compare answers/traces/cost, investigate diffs before cutover.

**5. What state needs backup/restore?**

Session/task state, approvals, eval/trace history — with restore drills, not just backups.

## Mastery check

- Write the strangler plan: identity, isolation, eval gates, observability, ceilings.

- Audit every cache/index/state key for tenant namespacing.

- Build the eval gate and canary/rollback triggers before the second tenant.

- Load-test a looping agent against per-tenant cost ceilings.

## Sources

- Seed post, Hossein Hashemi, 2026-12-28 — https://lnkd.in/p/dBBcBPmF (exact wording unverified in public search; FDE/business-value framing is the poster's, not the course's)

- Addy Osmani, *Agent Engineer* course (personal open-source, Google ADK stack — not an Anthropic course) — https://addyosmani.com/agents/

- Addy Osmani, agent-engineer repo (Apache-2.0) — https://github.com/addyosmani/agent-engineer

- Addy Osmani (author page: MTS at Anthropic, Claude Code; ex-Google Cloud AI) — https://addyosmani.com/

- Comparator: Microsoft, *AI Agents for Beginners* (18 lessons) — https://github.com/microsoft/ai-agents-for-beginners

- Comparator: Hugging Face, *Context Course* — https://huggingface.co/learn/context-course/unit0/introduction.md
