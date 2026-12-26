---
title: Booking / inventory family
group: 16 · Case playbooks & pattern recognition
order: 325
---
# Booking / inventory family

## Prompt, objective, constraints
Design a booking/inventory system: hotels, flights, event tickets, or appointments where a finite resource is searched, held, paid for, and confirmed without overselling. Objective: atomic reservation under contention, hold expiry, payment integration, and search/availability consistency. Constraints: browsing traffic dwarfs booking traffic; availability shown in search may be stale, but confirmation must never oversell; abandoned holds must release inventory promptly.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| search             |     | hold with expiry   |     | inventory (source  |
| availability       | --> |                    | --> | of truth)          |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- release / confirm ----+
```

## Clarifying questions
Resource model: unique units (seat 14A) or pooled counts (rooms of a type)? Overbooking policy allowed? Hold duration during checkout? Payment timing: pay at booking or at property? Cancellation/refund rules and waitlists? Search scale and freshness expectations? Multi-channel inventory (own site plus partners) sharing one pool?

## Structure
Search path: index/cache of properties and rates, availability approximated and refreshed by events. Booking path: reservation service → inventory store (authoritative counts/units) → hold with TTL → payment → confirm/cancel state machine → notifications and partner sync. Supporting: pricing service, fraud checks, waitlist, overbooking controls, audit log of inventory changes.

## Quantified model solution
Hypothetical hotel platform: 1M properties, 50M room-nights inventory, search 20k QPS peak, bookings 200/s peak. Search reads are served from an index plus cached availability snapshots updated via change events; a stale "available" that fails at checkout is a UX cost, while stale "sold out" loses sales — bias snapshots toward availability with fast correction. The authoritative inventory record per (property, room_type, date) holds total, held, and confirmed counts. Reservation is a conditional atomic update:

```
UPDATE inventory SET held = held + 1
WHERE property=? AND room_type=? AND date=? AND held + confirmed < total
-- 0 rows updated => sold out; no oversell race
hold expires after 10 min -> release job decrements held, idempotently
confirm: held-1, confirmed+1 in one transaction with booking record
```

Unique-unit variant (seats): row per seat with status available/held/booked and compare-and-swap transitions. Contention is concentrated: a popular concert on-sale may see 100k attempts for 20k seats in minutes. Mitigations: virtual waiting room/queue with fair admission, per-user purchase limits, bot controls, and inventory sharding by section so locks do not serialise the whole venue. Payment failure or timeout releases the hold; idempotency keys on booking creation prevent duplicate reservations on retry. Overbooking, where business allows, is a controlled parameter (total + allowance) with denied-boarding compensation workflow, not an accident.

Date-range bookings touch multiple inventory rows (each night); acquire in deterministic order within one transaction to avoid partial holds and deadlocks. Pricing is computed at hold time and locked for the hold duration, so the price cannot change mid-checkout.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| Pooled counts with conditional update | rooms, general admission | specific-unit selection |
| Per-unit rows + CAS | seats, unique resources | row count, query complexity |
| Hold-then-pay | checkout UX, payment latency | inventory locked by abandoners |
| Pay-first, refund on failure | simpler inventory | refunds, chargebacks, UX |
| Strong availability in search | accuracy | search latency/cost at scale |
| Cached availability + checkout truth | search scale | occasional checkout disappointment |
| Waiting room queue | on-sale fairness, load control | added UX friction |

## Scaling and cloud mapping
Inventory store partitioned by property/venue ID; hot events get dedicated capacity and queue admission. AWS: Aurora/DynamoDB with conditional writes, ElastiCache availability cache, SQS hold-expiry, OpenSearch. GCP: Cloud SQL/Spanner, Memorystore, Pub/Sub, Agent Search (formerly Vertex AI Search). Azure: Azure SQL/Cosmos DB, Azure Managed Redis, Service Bus, Foundry IQ (Azure AI Search). Multi-region: inventory home region per property; search global and eventually consistent; booking writes route home, accepting latency for correctness.

## Failure modes & traps
Check-then-book race without atomic conditional update oversells under concurrency. Holds never expiring because the release job died — use TTL plus a sweeper, both idempotent. Payment succeeded but confirmation crashed: reconcile via payment state machine and booking lookup by idempotency key. Search cache promising rooms that checkout rejects repeatedly, eroding trust — measure and bound staleness. Bots hoarding holds during on-sales. Partner channels selling from stale allotments — central inventory or partitioned allotments with reconciliation.

## Interview follow-ups
**Q: Two users, last room, same millisecond?** A: Conditional atomic update admits one; the other gets sold-out and alternatives/waitlist offer.
**Q: User abandons checkout?** A: Hold TTL (5-15 min) releases inventory; reminders optional; release is idempotent.
**Q: Flash sale, 50× traffic?** A: Waiting room with randomised fair admission, per-user limits, bot defence, inventory sharded by section.
**Q: Overbooking strategy?** A: Explicit allowance by predicted no-show rate, compensation workflow, hard cap — a business parameter in the model.
**Q: Price changes during checkout?** A: Price locked at hold creation for the hold window; quote ID carries the terms.

## Rubric & closing
Strong answers separate approximate search availability from authoritative booking, use atomic conditional updates, and design hold expiry plus idempotency. Closing: "Search runs on cached, event-refreshed availability for scale, while booking serialises on the authoritative inventory record with a conditional update that makes oversell impossible. Holds with TTL bridge payment, idempotency keys make retries safe, and queues plus purchase limits absorb on-sale contention. The invariant — never confirm more than capacity plus an explicit overbooking allowance — holds under concurrency and partial failure."

## Cheat sheet
- Atomic conditional decrement: held+confirmed < total, or no booking.
- Hold TTL 5-15 min + idempotent sweeper release.
- Search availability approximate; checkout is truth.
- Multi-night: lock rows in deterministic order, one transaction.
- On-sale: waiting room, per-user limits, bot controls, sharded inventory.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
