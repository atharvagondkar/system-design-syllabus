---
title: 'Design a Google ADK / Gemini agent deployment at scale: session/state stores, sub-agent tree runtime, Agent Runtime vs own containers, A2A exposure and versioning'
group: 17 · Latest AI systems design
order: 524
---

# Design a Google ADK / Gemini agent deployment at scale: session/state stores, sub-agent tree runtime, Agent Runtime vs own containers, A2A exposure and versioning

> 17.2 Multi-agent systems design · Agent Engineer course

## Definition

Designing a Google ADK / Gemini agent deployment at scale means architecting around externalised session/state stores, a sub-agent tree runtime with bounded fan-out, a deliberate Agent Runtime versus own-containers decision, A2A exposure of the agent as a service, and versioning that survives prompt, tool and model changes. Workers are stateless; state is scope-aware (app/user/session keys with TTL, encryption and tenancy isolation); every tree node carries budgets and timeouts with defined partial-failure semantics; eval gates and tracing run per node, not just at the root. Scale breaks first on state hot spots, fan-out cost and downstream tool rate limits — rarely on model quality.

> Evidence note: Attribution note: *Agent Engineer* is Addy Osmani's personal free open-source (Apache-2.0) 19-lesson course on a Google ADK/Vertex stack (addyosmani.com/agents, github.com/addyosmani/agent-engineer, created 2026-03-19). The author is now a Member of Technical Staff at Anthropic working on Claude Code (ex-Google Cloud AI director) — it is **not an Anthropic course**, and ADK is Google's. The FDE / business-value angle in seed posts is the poster's framing, not the course's: the course targets software engineers building and shipping agents and has no customer-discovery, pilot, adoption or value module. Do not confuse it with Osmani's separate *agent-skills* pack (the other "19"). Seed post exact wording is unverified in public search. Hypothetical numbers labelled.

## Intuition

A single ADK agent on a laptop hides every scaling question: state in memory, one user, tools that never rate-limit, a tree that delegates twice. At ten thousand concurrent sessions the arithmetic changes — coordinator plus specialists plus tool turns multiply model calls per session, session writes amplify, and the CRM behind the billing specialist becomes the real capacity ceiling. The architecture response is boring on purpose: externalise state with sharding and TTL, bound fan-out, queue and rate-limit tool calls, cache shared-scope reads, sample traces, and put per-tenant cost ceilings in from day one. Managed runtime versus own containers is then a control/residency/cost decision, not a rescue.

## How it works / Formal framework

- **Stateless workers, externalised state.** Agent workers hold no session state; stores key by scope (app/user/session) with tenant isolation, TTL, encryption at rest and deletion paths. Shard by user/tenant to avoid hot partitions; cache app:/user: reads; temp: scratch never reaches the store.

- **Sub-agent tree runtime.** Delegation fan-out limits, per-node step/token/wall-clock budgets, timeouts and cancellation propagation. Partial failure degrades to a safe partial answer or human handoff with state intact; irreversible steps checkpoint before execution and writes are idempotent.

- **Agent Runtime vs own containers.** Managed sessions, Memory Bank and tracing versus Cloud Run/GKE control for VPC, data residency, cost and portability. Decide per tenant class if needed; keep prompts, tools, evals and state schema portable so the decision is reversible.

- **A2A exposure and versioning.** Publish the agent as an A2A service with authenticated task lifecycle, capability description, and versioned compatibility: old clients keep working through prompt/tool/model upgrades, with contract tests and canary cohorts per version.

- **Eval gates and tracing per node.** Trajectory evals in CI per specialist, online acceptance/override metrics, trace sampling that preserves error and high-cost paths. Cost per resolved task by tenant is a first-class SLO with ceilings and alerts.

- **Capacity arithmetic.** Sessions times calls per session times latency sets concurrency demand; tool backends and state-store write rates usually cap first. Rate-shape by tenant, route simple intents to smaller models, and load-test the tree, not the root agent alone.

$$ \text{model calls/s} \approx \frac{\text{concurrent sessions} \times \text{calls per session}}{\text{mean call latency}} $$

## Diagram

```text
Clients / A2A peers -> gateway (auth, tenant, version)
  -> stateless ADK workers (coordinator + specialists, budgets)
  -> state store (scope keys, TTL, sharded) + Memory Bank
  -> tools via rate-limited, idempotent adapters
  traces/evals/cost ceilings per node and tenant
```

## Worked example

Hypothetical worked example (illustrative only). Ten thousand concurrent support sessions averaging six model calls each at two seconds per call imply roughly thirty thousand calls per second of sustained demand before tool latency — the design response is not more quota first: route simple intents to a small model, cache billing lookups, bound specialist fan-out, shard session state by user, and rate-shape per tenant so one customer's spike cannot starve others. The CRM tool backend, capped far below model throughput, gets a queue with deadline-aware shedding and a labelled degraded answer. Canary by tenant cohort on every prompt/model change, with trajectory evals gating promotion. Numbers are invented to show the arithmetic; state, fan-out and tool ceilings breaking before model quality is the lesson.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|

| Agent Runtime (managed) | Sessions/tracing/Memory Bank handled; fast | Runtime gravity; residency/cost control | Vertex estate, speed over control |

| Own containers (GKE/Cloud Run) | VPC/residency/cost/portability control | You own sessions, scaling, tracing | Regulated tenants, multi-cloud |

| Single-agent service | No tree fan-out; simpler capacity | Context/tool-surface bloat | Overlapping intents, small scope |

| Workflow-graph runtime | Deterministic, durable steps | Ceremony for open-ended routing | Regulated known processes |

## Deployment — AWS / GCP / Azure

- **GCP (primary):** Agent Runtime/Vertex AI for managed sessions and Memory Bank, or Cloud Run/GKE workers; Memorystore/Firestore-class state stores; Cloud Trace/Monitoring; verify current service specifics.

- **AWS:** Bedrock Agents or ECS/EKS workers, DynamoDB/ElastiCache state, Step Functions where durable workflow fits, CloudWatch/X-Ray tracing; verify specifics.

- **Azure:** AI Foundry or Container Apps/AKS workers, Cosmos DB/Redis state, Azure Monitor/Application Insights; verify specifics.

- **Cross-cloud:** Scope/state semantics, budgets, A2A contracts and eval gates live in your service so behaviour is identical per cloud; managed parity is not guaranteed.

## Failure modes & traps

- Session state in worker memory — scaling and failover become data loss.

- Unbounded sub-agent fan-out; cost and tail latency multiply silently.

- Customer data in app: scope or unsharded state keys creating hot partitions and leaks.

- A2A exposure without versioning; every prompt change breaks peers.

- Load-testing the root agent while tool backends and state writes cap production.

## Interview follow-ups

**1. What breaks first at 10k concurrent sessions?**

State-store hot spots/write amplification, fan-out model-call cost, downstream tool rate limits, trace volume — in roughly that order.

**2. Agent Runtime or own containers?**

Managed speed/tracing vs VPC/residency/cost/portability; keep artefacts portable either way, decide per tenant class.

**3. How do you version an A2A agent?**

Versioned capability/task contracts, contract tests, canary cohorts, old-version support window.

**4. Partial tree failure semantics?**

Safe partial answer or human handoff with state intact; checkpoint irreversible steps; never silent double-execution.

**5. How do you cap cost per tenant?**

Per-tenant budgets/ceilings, model routing, fan-out bounds, cost-per-resolved-task SLO with alerts.

## Mastery check

- Draw the deployment: workers, state store, tool adapters, A2A gateway, tracing.

- Do the capacity arithmetic for 10k sessions and name the first ceiling.

- Specify state keys, TTL, sharding and deletion per scope.

- Write the versioning/canary plan for prompt, tool and model changes.

## Sources

- Seed post, Hossein Hashemi, 2026-12-28 — https://lnkd.in/p/dBBcBPmF (exact wording unverified in public search; FDE/business-value framing is the poster's, not the course's)

- Addy Osmani, *Agent Engineer* course (personal open-source, Google ADK stack — not an Anthropic course) — https://addyosmani.com/agents/

- Addy Osmani, agent-engineer repo (Apache-2.0) — https://github.com/addyosmani/agent-engineer

- Addy Osmani (author page: MTS at Anthropic, Claude Code; ex-Google Cloud AI) — https://addyosmani.com/

- Comparator: Microsoft, *AI Agents for Beginners* (18 lessons) — https://github.com/microsoft/ai-agents-for-beginners

- Comparator: Hugging Face, *Context Course* — https://huggingface.co/learn/context-course/unit0/introduction.md
