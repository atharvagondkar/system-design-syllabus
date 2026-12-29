---
title: 'Design MCP Events without sessions: webhook ingress, fan-out, ordering and backpressure on AWS, GCP and Azure'
group: 17 · Latest AI systems design
order: 518
---
# Design MCP Events without sessions: webhook ingress, fan-out, ordering and backpressure on AWS, GCP and Azure

> 17.1 Agent protocols: MCP, A2A & interoperability

## Definition

Design server-initiated MCP event delivery for a stateless-core protocol: no protocol sessions to push down, Events as a beta extension, and push/webhook standardisation still on the roadmap. The system must accept signed events from many sources, match them against a subscription registry, fan out to agent consumers with per-aggregate ordering, absorb duplicates and bursts, support replay after disconnect, and isolate slow or revoked consumers — across tenants, at scale, with honest semantics: at-least-once delivery, ordering per partition key only, exactly-once action via idempotent consumers. Cloud choice changes service names, not the design: ingress gateway, durable log or queue, subscription and dedupe stores, delivery workers, dead-letter handling and observability exist on AWS, GCP and Azure.

> Evidence note: built from public LinkedIn posts paraphrased 2026-12-29 and primary MCP/Claude sources; author claims are labelled unverified, roadmap items are not firm commitments, and beta/stable/GA status is stated per primitive. Worked examples use hypothetical numbers, labelled as such, unless a source is named.

## Intuition

The stateless core is a gift to this design if you accept its terms: because no connection holds session truth, the durable log becomes the truth and every consumer position is an explicit cursor. Fan-out systems fail in predictable places — hot partitions, retry storms, one slow consumer blocking shared queues, subscription lookups becoming the bottleneck, and replay windows quietly exceeding storage budgets. Designing for those failures first, with partitioning, coalescing, per-subscription isolation and reconciliation as the long-tail fallback, is the difference between an event platform and a webhook receiver with ambitions. Beta protocol status adds one more rule: isolate the wire format behind an adapter so standardisation changes a module, not the platform.

## How it works / Formal framework

- **Signed ingress and schema registry.** Gateway validates signatures, replay windows and versioned event schemas before anything enqueues; unversioned payloads are rejected, not best-effort parsed.
- **Subscription registry as control plane.** Who subscribed to what, with which scopes, filters, cadence and expiry; delivery-time authorisation re-checks registry state so revocation stops queued events.
- **Partitioned durable log and fan-out.** Partition by tenant and aggregate for ordering; delivery workers per partition with per-subscription queues so slow consumers cannot block neighbours.
- **Dedupe, cursors, replay, dead letters.** Stable event IDs with dedupe store, per-subscription cursors and gap detection, bounded retention with reconciliation beyond it, dead-letter queues with replay-after-fix tooling.
- **Backpressure and burst economics.** Per-tenant and per-subscription rate limits, coalescing bursty triggers to latest state, urgency classes with load shedding, hot-partition splitting.

The quantitative spine is:

$$\text{fan-out writes}=\text{events}\times\text{matching subscriptions}\qquad \text{retention cost}=\text{event rate}\times\text{retention window}\times\text{event size}$$

Fan-out multiplication and retention arithmetic size the platform: a popular source with many subscribers, not raw event rate, usually dominates cost. Coalescing and filter pushdown attack the first term; bounded retention plus reconciliation caps the second.

## Diagram

```text
Signed webhook ingress, schema validation
        |
        v
Durable log partitioned by tenant and aggregate
        |
        v
Subscription registry match, authorisation check
        |
        v
Per-subscription delivery: dedupe, order, coalesce
        |
        v
Agent trigger adapter, idempotent action, audit
```

## Worked example

Hypothetical worked example (illustrative numbers only). The platform serves 50,000 tenants, peak 20,000 events per second, average fan-out of 4 subscriptions per event, so delivery writes peak near 80,000 per second before coalescing. Partitioning by tenant and aggregate keeps ordering where it matters; the hottest repository partition, generating CI bursts of 900 events per minute, coalesces to one trigger per five minutes per subscription, cutting its fan-out by over 95%. Retention is seven days at an average 2KB per event: roughly 24TB before replication at sustained peak, which forces the honest conversation — tiered storage, shorter hot retention, and reconciliation scans for older gaps. A provider retry storm triples ingress for ten minutes; dedupe absorbs it, delivery lag p95 rises from 2 to 40 seconds for low-urgency classes while promoted classes stay under 5 seconds via urgency lanes. Revocation drill: disabling a tenant stops its queued deliveries within one registry propagation cycle, verified in audit.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Direct webhook-to-agent calls | Minimal machinery, low latency at small scale | No replay, no isolation, retry storms hit agents directly | Single-tenant prototypes |
| Durable log plus fan-out workers | Replay, isolation, backpressure, auditable semantics | Platform to operate: registry, dedupe, cursors, DLQs | Multi-tenant production default |
| Long-lived connections per agent | Push latency, simple mental model | Session state returns, sleep/roam breaks delivery, scaling cost | Single-host, always-connected clients |
| Polling reconciliation only | Simplest correctness, no beta dependency | Latency and read cost at scale, no true reactivity | Fallback layer under any design |

State semantics in the design doc's first paragraph: at-least-once, per-aggregate ordering, bounded replay, idempotent action. Reviewers should never have to infer them from diagrams.

## Failure modes & traps

- Fan-out through shared queues where one slow subscription blocks every neighbour.
- Subscription matching done by scanning, becoming the hidden bottleneck at scale.
- Retention promises made without the storage arithmetic, discovered during the first outage replay.
- Exactly-once language in customer material for an at-least-once system.
- Beta wire format wired through the platform instead of isolated in an adapter.

## Interview follow-ups

**1. How do you shard the subscription registry?**
By tenant with cached match results invalidated on registry change; match cost measured as a first-class latency component, not an afterthought.

**2. Hot partition from one viral source?**
Sub-key splitting plus coalescing and per-subscription caps; ordering guarantees narrow to the sub-aggregate explicitly rather than breaking silently.

**3. Replay storm after a regional outage?**
Cursor-based replay with rate limits, urgency lanes and coalescing; reconciliation diff preferred over replaying ancient triggers one by one.

**4. Multi-region active-active?**
Partition ownership per region with explicit failover and cursor portability; global ordering is not on offer and the design says so.

**5. Cost controls that matter most?**
Filter pushdown before fan-out, coalescing, tiered retention, and per-tenant budgets with shedding by urgency class.

## Mastery check

- Draw ingress, log, registry, fan-out and adapter with failure paths.
- Size fan-out, retention and dedupe from stated traffic assumptions.
- Specify backpressure, coalescing and urgency shedding rules.
- Map every box to AWS, GCP and Azure managed services.

## Sources

- Sydney Runkle, 2026-12-28, seed post: all-in on MCP for 2027, persistent agents, Tasks/Events/Skills/Elicitation/Apps, roadmap — https://lnkd.in/p/dFbmWssC (author claims labelled; 6B downloads unverified)
- MCP project, roadmap (updated 2026-11-16; current thinking, not firm commitments; next spec targeted 2027-03-30) — https://modelcontextprotocol.io/development/roadmap (primary source)
- MCP TypeScript SDK docs, Events extension (Beta, SEP-3415) — https://ts.sdk.modelcontextprotocol.io/v2/servers/events.html (primary source)
- Saad El Yousfi, 2026-08-23, MCP roadmap take: push events, identity auditability, progressive discovery — https://www.linkedin.com/posts/sael-you_the-mcp-roadmap-dropped-today-the-one-change-activity-7497361378958045184-Ajtm (author claims unverified; 'first-class primitive' overstates roadmap status)
- Re-verify fast-changing spec, extension-status and host-support claims against primary documentation before building or teaching; treat reported numbers as author claims until replicated.
