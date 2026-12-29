---
title: 'Design the framework-abstraction layer: one harness interface over ADK/LangGraph/OpenAI SDK, portability seams and migration/exit architecture'
group: 17 · Latest AI systems design
order: 526
---

# Design the framework-abstraction layer: one harness interface over ADK/LangGraph/OpenAI SDK, portability seams and migration/exit architecture

> 17.3 Agent harness, context & memory engineering · Agent Engineer course

## Definition

Designing the framework-abstraction layer means defining one thin harness interface — run/step, tool registry, state checkpoint, human-in-the-loop interrupt, trace/eval hooks — with adapters for ADK, LangGraph and the OpenAI Agents SDK, while keeping prompts, tool contracts, eval sets and state schema framework-neutral. Contract tests run per adapter; migration/exit architecture (dual-run shadow, traffic shifting, state export, measured cost of exit) is designed at adoption, not during a forced move. The anti-pattern is a lowest-common-denominator abstraction that hides the very primitives you chose a framework for. Own the seams, rent the loop.

> Evidence note: Attribution note: *Agent Engineer* is Addy Osmani's personal free open-source (Apache-2.0) 19-lesson course on a Google ADK/Vertex stack (addyosmani.com/agents, github.com/addyosmani/agent-engineer, created 2026-03-19). The author is now a Member of Technical Staff at Anthropic working on Claude Code (ex-Google Cloud AI director) — it is **not an Anthropic course**, and ADK is Google's. The FDE / business-value angle in seed posts is the poster's framing, not the course's: the course targets software engineers building and shipping agents and has no customer-discovery, pilot, adoption or value module. Do not confuse it with Osmani's separate *agent-skills* pack (the other "19"). Seed post exact wording is unverified in public search. Hypothetical numbers labelled.

## Intuition

Every framework decision eventually meets a migration: pricing changes, a tenant demands another cloud, a framework's state model fights your tenancy, or a better primitive appears elsewhere. Teams without seams rewrite; teams with a bloated abstraction layer maintain two frameworks' worth of complexity forever. The thin-interface discipline threads it: abstract only the seams that carry product behaviour — tools, state schema, interrupts, traces, evals — and let each adapter use its framework's native strengths underneath. Exit cost then becomes a measured quantity from dual-run drills, not an assertion in a strategy deck. This is distinct from picking a runtime; it is designing so the pick stays reversible.

## How it works / Formal framework

- **Thin harness interface.** run/step semantics, tool registry, checkpoint/restore, HITL interrupt bound to action payloads, trace/eval hooks. Anything not on this list is adapter-internal; resist abstracting framework-specific features into the interface.

- **Framework-neutral artefacts.** Prompts, tool contracts/schemas, eval sets, state schema and trace format live outside framework objects, versioned in your repo. These encode product behaviour and must survive any adapter swap unchanged.

- **Adapters with native strengths.** ADK adapter uses sub-agent trees and callbacks; LangGraph adapter uses graph checkpointing; OpenAI SDK adapter uses handoffs. The interface constrains seams, not internals — otherwise you paid for frameworks and use none of them.

- **Contract tests per adapter.** Same eval set, same trajectory assertions, same interrupt/checkpoint semantics run against every adapter in CI. Semantic drift between adapters is caught as a test failure, not a production surprise.

- **Migration/exit architecture.** Dual-run shadow on sampled traffic, traffic shifting by tenant cohort, state export/import with verification, rollback. Exit cost is measured by drill: engineer-weeks, quality delta, latency/cost delta.

- **When not to abstract.** One framework, one cloud, no plausible migration driver: skip the layer, keep artefacts portable, revisit when a second runtime is real. Abstraction without a migration hypothesis is speculative complexity.

$$ \text{exit cost} \approx \text{adapter rewrite} + \text{state migration} + \text{dual-run} - \text{portable artefacts} $$

## Diagram

```text
Product artefacts (prompts, tools, evals, state schema, traces)
  -> thin harness interface (run/step, registry, checkpoint, HITL)
  -> adapters: ADK | LangGraph | OpenAI Agents SDK
  contract tests + dual-run shadow prove interchangeability
```

## Worked example

Hypothetical worked example (illustrative only). A platform team supports tenants on two clouds and builds the thin interface with ADK and LangGraph adapters. Contract tests catch a semantic drift: one adapter retries a non-idempotent tool by default, the other does not — fixed in the adapter, asserted in CI thereafter. A quarterly exit drill dual-runs five percent of sampled traffic on the secondary adapter and measures quality, latency and cost deltas plus the state-export path, producing a real exit-cost number for planning. When a tenant later mandates the second cloud, migration is a traffic shift, not a project. Invented scenario; thin seams, neutral artefacts, contract tests and measured exit are the design.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|

| Thin interface + adapters | Reversible framework choice; native strengths kept | Adapter maintenance; semantic drift risk | Multi-cloud/tenant-driven runtimes |

| Single framework, portable artefacts | Simplest; exit possible but unmeasured | Migration is a project when it comes | One estate, stable requirements |

| Lowest-common-denominator layer | Uniform API everywhere | Hides chosen primitives; double complexity | Rarely — anti-pattern |

| From-scratch harness | Total control; no adapter drift | You own durability/evals/tracing | Extreme audit/control needs |

## Deployment — AWS / GCP / Azure

- **AWS:** Portable containers on ECS/EKS, DynamoDB/ElastiCache state export, IaC parity; verify specifics.

- **GCP:** Cloud Run/GKE or Agent Runtime adapter, Firestore/Memorystore state, Cloud Trace; verify specifics.

- **Azure:** Container Apps/AKS, Cosmos DB/Redis state, Azure Monitor; verify specifics.

- **Cross-cloud:** Interface, artefacts and contract tests are cloud-neutral; adapters absorb managed-service differences.

## Failure modes & traps

- Abstracting everything, including framework-specific strengths, into a bland common API.

- Prompts/tools/evals trapped in framework objects despite the interface.

- Adapters with drifting retry/interrupt/checkpoint semantics and no contract tests.

- Exit cost asserted, never drilled with dual-run and state export.

- Building the layer with no plausible migration driver — speculative complexity.

## Interview follow-ups

**1. What belongs in the interface?**

Run/step, tool registry, checkpoint, HITL interrupt, trace/eval hooks — seams carrying product behaviour, nothing more.

**2. How do you prevent adapter drift?**

Contract tests: same evals, trajectory assertions and interrupt semantics against every adapter in CI.

**3. How is exit cost measured?**

Dual-run shadow drills: quality/latency/cost deltas, state export verification, engineer-time estimate from the drill.

**4. When do you skip abstraction?**

Single framework/cloud with no migration driver; keep artefacts portable and revisit when a second runtime is real.

**5. How does this differ from runtime choice?**

Runtime choice picks where agents run; abstraction design keeps that pick reversible across frameworks.

## Mastery check

- Define the thin interface and list what deliberately stays adapter-internal.

- Move prompts/tools/evals/state schema into framework-neutral artefacts.

- Write contract tests and run them against two adapters.

- Run a dual-run exit drill and record measured exit cost.

## Sources

- Seed post, Hossein Hashemi, 2026-12-28 — https://lnkd.in/p/dBBcBPmF (exact wording unverified in public search; FDE/business-value framing is the poster's, not the course's)

- Addy Osmani, *Agent Engineer* course (personal open-source, Google ADK stack — not an Anthropic course) — https://addyosmani.com/agents/

- Addy Osmani, agent-engineer repo (Apache-2.0) — https://github.com/addyosmani/agent-engineer

- Addy Osmani (author page: MTS at Anthropic, Claude Code; ex-Google Cloud AI) — https://addyosmani.com/

- Comparator: Microsoft, *AI Agents for Beginners* (18 lessons) — https://github.com/microsoft/ai-agents-for-beginners

- Comparator: Hugging Face, *Context Course* — https://huggingface.co/learn/context-course/unit0/introduction.md
