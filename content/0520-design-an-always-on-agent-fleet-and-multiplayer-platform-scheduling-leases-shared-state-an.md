---
title: 'Design an always-on agent fleet and multiplayer platform: scheduling, leases, shared state and blast-radius control'
group: 17 · Latest AI systems design
order: 520
---
# Design an always-on agent fleet and multiplayer platform: scheduling, leases, shared state and blast-radius control

> 17.2 Multi-agent systems design

## Definition

An always-on agent fleet combines trigger subscriptions (Events, beta), background work (Tasks, beta extension and GA in Claude), durable session state under a stateless protocol core, and — for multiplayer — shared sessions with several participants of differing authority. The platform design covers a session and agent registry with desired-state records, a scheduler for wake-ups and background tasks, a lease service guaranteeing single-owner execution with fencing, versioned state stores with per-participant views, presence and shared-artefact concurrency, and blast-radius controls: per-agent and per-tenant budget caps, concurrency ceilings, sandboxing, and kill switches at agent, tenant and fleet level. Identity roadmap work (DPoP, Workload Identity Federation, ID-JAG) strengthens workload proof and delegation; the fleet, scheduling and attribution design remain the platform team's.

> Evidence note: built from public LinkedIn posts paraphrased 2026-12-29 and primary MCP/Claude sources; author claims are labelled unverified, roadmap items are not firm commitments, and beta/stable/GA status is stated per primitive. Worked examples use hypothetical numbers, labelled as such, unless a source is named.

## Intuition

Always-on multiplies every agent risk by the hours nobody is watching. Cost risk becomes idle burn across thousands of sessions; correctness risk becomes split-brain owners acting twice; security risk becomes one compromised agent reaching across tenants or participants. The platform answer is control-plane discipline: desired state declared, ownership leased and fenced, budgets enforced server-side, every action attributed, and kill switches drilled like fire exits. Multiplayer adds the rule that shared context never implies shared authority. Fleets that skip the control plane demo beautifully and get switched off by the first finance review, incident review or audit — usually in that order.

## How it works / Formal framework

- **Registry and desired state.** Agent and session records declare triggers, tools, budgets, participants and policy; reconcilers drive actual state toward desired, making drift visible and auditable.
- **Scheduler and lease service.** Wake-ups and background tasks scheduled with fairness per tenant; single-owner execution via leases plus fencing tokens checked on every write.
- **State stores with participant views.** Versioned session and artefact state, redacted per participant, optimistic concurrency or CRDT where concurrent edits are real, presence as soft state.
- **Budget, concurrency and idle economics.** Per-agent and per-tenant spend and concurrency caps, sleep and compaction for idle sessions, wake-on-event, cost attribution per agent-day.
- **Blast-radius control.** Sandboxed tool execution, tenant isolation, per-identity authorisation, kill switches at agent, tenant and fleet level, drilled and verified against billing and action meters.

The quantitative spine is:

$$\text{fleet idle cost}=\sum_{\text{sessions}}(\text{resident}+\text{storage}+\text{heartbeat})\qquad \text{max blast radius}=\min(\text{budget cap},\text{concurrency cap}\times\text{action cost})$$

Two ceilings define whether the fleet survives review: idle cost summed over every session, and the maximum damage one runaway or compromised agent can do before caps stop it. Both are design outputs, not operational hopes.

## Diagram

```text
Registry: desired state, budgets, participants
        |
        v
Scheduler wakes sessions, leases assign owners
        |
        v
Workers execute triggers and tasks, fenced writes
        |
        v
Shared state versioned, views redacted per participant
        |
        v
Caps, audit, kill switches bound blast radius
```

## Worked example

Hypothetical worked example (illustrative numbers only). A fleet holds 100,000 always-on sessions across 800 tenants. Resident-worker idle cost models at $0.42 per agent-day, or $42,000 a day doing nothing; durable state plus wake-on-event workers cuts idle to $0.05, about $5,000 a day, with wake p95 under two seconds. A popular trigger fires for 20,000 sessions in one minute: scheduler fairness queues by tenant, coalescing collapses repeat triggers, and concurrency caps keep downstream tool load inside contracted limits. A compromised agent attempts rapid tool calls across tenant boundaries: per-identity authorisation denies cross-tenant access, budget cap halts its spend at the ceiling, and the tenant kill switch stops triggers, tasks and billing within a minute, verified on meters. Multiplayer sessions in the same fleet pass audit sampling with 100% attribution completeness — requester, approver, delegation chain on every action.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Resident worker per session | Simple ownership, low wake latency | Idle cost scales linearly with sessions | Small fleets, latency-critical niches |
| Durable state plus wake-on-event | Idle economics work at fleet scale | Wake latency and lease discipline to engineer | Always-on default |
| Actor platform per session | Natural ownership and ordering | Platform lock-in and operational depth required | Very large fleets with platform team |
| Shared pool, no ownership discipline | Maximum utilisation on paper | Split-brain actions, attribution gaps, noisy neighbours | Never for acting agents |

Drill the three reviews before launch: finance (idle cost per agent-day), incident (kill switch and split-brain), audit (attribution completeness). The design that passes all three on paper still must pass them in game days.

## Failure modes & traps

- Idle cost discovered by finance after launch, ending the programme wholesale.
- Leases without fencing, allowing paused owners to act after losing ownership.
- Budget caps enforced in prompts or client code instead of server-side policy.
- Multiplayer authority following the session creator across participants.
- Kill switches that stop new triggers but leave background tasks and spend running.

## Interview follow-ups

**1. Thundering herd on a market-open trigger?**
Scheduler fairness, jitter, coalescing and concurrency ceilings per tenant and downstream tool; promoted urgency classes get reserved capacity.

**2. Session state schema migration across a live fleet?**
Versioned schemas with lazy migration on wake and dual-read during transition; desired-state registry tracks migration progress per cohort.

**3. Where do Tasks fit the fleet scheduler?**
Background tasks are scheduled work with the same lease, budget and attribution discipline; task handles are fleet-visible, cancellable and capped.

**4. Multi-region fleet placement?**
Session home region with explicit failover and cursor/state portability; data-residency constraints pin tenants, and the design states consistency per state class.

**5. First dashboard for fleet health?**
Idle cost per agent-day, wake latency, lease conflicts and fenced writes, budget-cap hits, attribution completeness, kill-switch drill time.

## Mastery check

- Draw control plane, scheduler, lease service and state stores with failure paths.
- Size idle cost and blast radius from stated fleet assumptions.
- Specify budget, concurrency and kill-switch enforcement server-side.
- Map the platform to AWS, GCP and Azure managed services.

## Sources

- Sydney Runkle, 2026-12-28, seed post: all-in on MCP for 2027, persistent agents, Tasks/Events/Skills/Elicitation/Apps, roadmap — https://lnkd.in/p/dFbmWssC (author claims labelled; 6B downloads unverified)
- MCP project, roadmap (updated 2026-11-16; current thinking, not firm commitments; next spec targeted 2027-03-30) — https://modelcontextprotocol.io/development/roadmap (primary source)
- MCP project, 2026-07-28 spec release: stateless core, MRTR elicitation, cache hints — https://blog.modelcontextprotocol.io/posts/2026-07-28/ (primary source)
- Darko Herceg, 2026-07-19, future of MCP 2027: stateless, Tasks, Enterprise-Managed Authorization, Apps, Server Cards — https://www.linkedin.com/posts/darko-herceg-073a322b9_the-future-of-mcp-whats-coming-in-2027-activity-7484607997344710656-ysAb (pre-spec-final; Server Cards still beta/working-group)
- Re-verify fast-changing spec, extension-status and host-support claims against primary documentation before building or teaching; treat reported numbers as author claims until replicated.
