---
title: Ride-hailing / delivery matching family
group: 16 · Case playbooks & pattern recognition
order: 326
---
# Ride-hailing / delivery matching family

## Prompt, objective, constraints
Design ride-hailing/delivery matching: riders request trips, nearby drivers receive offers, one accepts, both track each other live, trip completes with payment and rating. Objective: geospatial indexing, real-time location ingestion, matching under latency constraints, and surge/ETA systems. Constraints: matching decisions in seconds; driver locations update every few seconds; supply/demand imbalance is local and temporal; safety and fraud signals matter.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| rider + driver     |     | geo index +        |     | trip state machine |
| location           | --> | matching           | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- ETA / surge feedback ----+
```

## Clarifying questions
Scale: cities, drivers online, requests/minute peak? Vehicle classes and pooling/shared rides? Matching objective: nearest, ETA, fairness, utilisation? Pricing: upfront, metered, surge policy and caps? Delivery variant constraints (batching, time windows)? Offline/dead-zone behaviour? Safety: identity verification, trip sharing, emergency features?

## Structure
Location ingestion: driver app → gateway → location service updating a geospatial index (geohash/S2/H3 cells) with TTL. Matching service: candidate drivers by expanding rings → ETA via routing engine → offer dispatch with timeout → accept locks trip. Trip service: state machine (requested → matched → arriving → in-trip → completed), live tracking pub/sub, payments, ratings. Supporting: pricing/surge computation per cell, maps/routing, notifications, fraud and safety systems.

## Quantified model solution
Hypothetical city-scale system: 500k drivers online peak nationally, location update every 4 s → 125k updates/s. Each update ~100 B → 12.5 MB/s ingest, trivial bandwidth; the cost is index writes and fan-out to tracking subscribers. Store latest location per driver in a geo-indexed in-memory store sharded by cell; history sampled to cold storage for analytics/disputes. Requests: 2M trips/day ≈ 23/s average, but peak hour and city concentration mean matching must handle thousands of requests/minute in one metro with p95 match decision under ~5 s including driver response time.

Matching algorithm: query drivers in the rider's cell and neighbours, filter by status/vehicle, rank by ETA (routing estimate, not straight-line), offer to best driver with 10-15 s accept window, cascade to next on decline/timeout; batch matching (assign several riders/drivers jointly every few seconds, Hungarian-style optimisation) improves global ETA in dense areas at slight latency cost. Supply/demand per cell drives surge multiplier and driver repositioning incentives; surge computed on smoothed windows to avoid oscillation. Trip state transitions are idempotent and server-authoritative; both apps render from server state plus location stream. Payment: pre-authorise at match, capture at completion, fare from distance/time or upfront quote with adjustment rules.

ETA quality is a product feature: routing engine with live traffic, pickup-point snapping, and walking time at dense venues; inaccurate ETAs cause cancellations more than long honest ones.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| Greedy nearest-driver offer | simplicity, low latency | global suboptimality, driver cherry-picking |
| Batch assignment (few-second windows) | dense markets, better total ETA | added wait, complexity |
| Geohash cells | simple prefix queries | boundary effects, uneven cell sizes |
| S2/H3 hierarchical cells | uniform, multi-resolution surge | library/ops complexity |
| Push offers to drivers | fast acceptance | notification reliability, fairness |
| Driver pull/broadcast board | driver autonomy (delivery) | race conditions, cherry-picking |
| Upfront pricing | rider trust | traffic variance risk on platform |

## Scaling and cloud mapping
Shard location and matching by geography; a metro is a natural partition, with cross-boundary handling at cell edges. AWS: API Gateway/ALB + ECS, ElastiCache geo structures or DynamoDB with geohash keys, Kinesis location stream, Location Service/maps. GCP: GKE, Memorystore, Pub/Sub, Maps Platform. Azure: AKS, Azure Managed Redis, Event Hubs, Azure Maps. Multi-region: city-home architecture; global services (accounts, payments) replicated, matching local to keep latency and failure blast radius small.

## Failure modes & traps
Stale driver locations matching riders to drivers who left — TTL expiry and freshness checks before offer. Boundary effects: nearest driver just across a cell border missed without neighbour expansion. Offer cascades serialising to 60 s waits — parallel offers with first-accept wins, carefully, or shorter windows. Surge oscillation from unsmoothed signals. GPS spoofing/fake trips for incentives — velocity plausibility, device signals, payout holds. Matching service outage stranding a city — degrade to broadcast mode, keep in-trip tracking independent.

## Interview follow-ups
**Q: Driver accepts, then cancels repeatedly?** A: Acceptance/cancellation metrics affect priority and incentives; rider rematched automatically with priority boost.
**Q: Airport queue fairness?** A: FIFO virtual queue by zone entry time, geofenced; matching overrides only by vehicle class.
**Q: ETA vs distance ranking?** A: ETA from routing with traffic; straight-line misleads across rivers/highways.
**Q: Pooling/shared rides?** A: Insertion-cost matching: detour added for existing passengers bounded by policy; complexity jumps, state assumptions.
**Q: Location update cost at 10×?** A: Adaptive update rate (moving vs idle, in-trip vs available), delta compression, cell-level aggregation for surge.

## Rubric & closing
Strong answers size location ingest, index by cells with neighbour expansion, rank by ETA, and design offer cascades plus surge smoothing. Closing: "Driver locations stream into a cell-sharded geo index with TTL freshness; matching expands rings around the rider, ranks by routed ETA, and offers with short accept windows, batching assignments in dense areas. Trip state is server-authoritative and idempotent, pricing responds to smoothed cell-level supply and demand, and geography shards both scale and failure. Safety, fraud, and payment holds are built into the trip lifecycle, not bolted on."

## Cheat sheet
- Location ingest: drivers × update rate; 500k/4s = 125k updates/s.
- Geo cells (geohash/S2/H3) + neighbour expansion; rank by ETA, not distance.
- Offer window 10-15 s, cascade or batch-assign in dense markets.
- Surge from smoothed per-cell supply/demand; cap and explain.
- TTL freshness before matching; server-authoritative trip state machine.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
