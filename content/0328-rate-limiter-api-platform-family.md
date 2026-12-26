---
title: Rate limiter / API platform family
group: 16 · Case playbooks & pattern recognition
order: 328
---
# Rate limiter / API platform family

## Prompt, objective, constraints
Design a rate limiter / API platform: enforce per-client quotas (requests per second/minute, burst allowances) across a fleet of API servers, with fair sharing, clear 429 responses, and usage analytics/billing. Objective: algorithm choice, distributed counter accuracy vs latency, and platform features (keys, tiers, quotas). Constraints: limiter must not become the bottleneck or single point of failure; decisions in single-digit milliseconds; limits per API key, user, IP, and endpoint tier.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| API clients        |     | gateway + quota    |     | counter store      |
|                    | --> | check              | --> | (sharded)          |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- usage metering ----+
```

## Clarifying questions
Limit dimensions: per key/user/IP/endpoint, global vs per-region? Accuracy requirement: strict billing-grade or approximate abuse protection? Burst tolerance? Latency budget added per request? Behaviour on limiter failure: fail open or closed? Tiers/plans and quota resets? Analytics/billing metering accuracy?

## Structure
Edge/gateway enforcement (API gateway or sidecar) → local in-memory counters with periodic sync, or centralised counter store (Redis) with atomic scripts → policy/config service (plans, limits) → usage metering pipeline → analytics/billing. Response contract: 429 with Retry-After and rate-limit headers (limit, remaining, reset).

## Quantified model solution
Hypothetical platform: 200k requests/s peak across 20 gateway nodes, 1M API keys. Central Redis check per request: 200k ops/s is within a Redis cluster's ability, but adds a network hop (~0.5-2 ms) and a hot dependency; Lua scripts make token-bucket refill-and-consume atomic. Algorithm choice:

```
token bucket: tokens += rate × elapsed, capped at burst; consume 1 per request
  smooth average rate + bounded burst; state = (tokens, last_refill_ts)
sliding window log: exact, memory heavy; sliding window counter: approximate, cheap
fixed window: simplest, boundary burst = 2x limit across window edge
GCRA (generic cell rate algorithm): token bucket equivalent, one timestamp state
```

Distributed approximation: each gateway enforces limit/N locally with periodic reconciliation — fast and available, but a client pinned to one node gets throttled early while global usage is low; acceptable for abuse protection, not billing. Hybrid: local buckets refilled from a central allocator in chunks (lease 100 tokens at a time), balancing accuracy and hop cost. Hot keys (one huge client) shard counters or handle at edge with dedicated buckets. Fail-open vs fail-closed by endpoint class: public read APIs fail open with local limits; expensive/auth endpoints fail closed or to conservative local caps. Metering for billing is a separate async pipeline counting accepted requests — do not bill from the limiter's approximate counters.

Headers and fairness: return X-RateLimit-Limit/Remaining/Reset and Retry-After; per-tenant fairness via weighted fair queuing at overload; separate limits for expensive endpoints (search, export, LLM calls) with cost-weighted tokens (one request = N tokens by estimated cost).

## Comparisons & trade-offs
| Algorithm | Accuracy | State/memory | Burst behaviour |
|---|---|---|---|
| Fixed window | boundary error 2× | tiny | burst at edges |
| Sliding window log | exact | O(requests) | smooth |
| Sliding window counter | approximate | tiny | mostly smooth |
| Token bucket | exact average | tiny (2 values) | controlled burst = bucket size |
| Leaky bucket | exact output rate | queue | no burst, added latency |
| Local-only counters | approximate globally | tiny | per-node fairness issues |
| Central Redis + Lua | accurate | store dependency | correct globally |

## Scaling and cloud mapping
Enforce at edge/gateway; counter store sharded by key hash; config propagated to gateways with versioning. AWS: API Gateway usage plans (basic), ElastiCache Redis, Lambda authorisers, Kinesis metering. GCP: Apigee/Cloud Endpoints, Memorystore, Pub/Sub metering. Azure: API Management policies, Azure Managed Redis, Event Hubs. Multi-region: per-region limits with global quota reconciliation, or home-region counters for strict plans; state the accuracy/latency trade explicitly.

## Failure modes & traps
Limiter store outage taking the API down (no fail-open plan) or removing all protection. Clock skew across nodes corrupting window maths — use monotonic time and store-side timestamps. Retry storms after 429 without Retry-After guidance. Limiting only by IP behind NATs/corporate proxies, punishing many users as one. Counting rejected requests against quota in a way that locks clients out permanently. Hot-key counter contention serialising a huge client's traffic.

## Interview follow-ups
**Q: Strict limit or approximate?** A: Abuse protection tolerates approximation for latency/availability; billing and contractual quotas need accurate metering, possibly async.
**Q: Client bursts legitimately (batch job)?** A: Token bucket burst allowance or scheduled quota windows; communicate via headers and docs.
**Q: Distributed accuracy without central hop?** A: Token leasing/chunked allocation, local buckets with sync, bounded error stated.
**Q: 429 handling contract?** A: Retry-After, limit headers, exponential backoff guidance, distinct codes for quota vs rate.
**Q: Cost-weighted limits for expensive endpoints?** A: Charge tokens by estimated cost class; separate buckets per endpoint tier.

## Rubric & closing
Strong answers pick token bucket/GCRA with reasoning, quantify the central-store hop, offer token leasing for scale, and separate metering from limiting. Closing: "Gateways enforce token buckets per key and endpoint tier, with counters in a sharded Redis using atomic scripts, or leased token chunks locally when latency demands. Responses carry limit headers and Retry-After, failure mode is chosen per endpoint class, and billing metering runs as its own accurate pipeline. The limiter adds milliseconds, not a single point of failure."

## Cheat sheet
- Token bucket: refill rate = sustained limit, bucket size = burst; GCRA equivalent.
- Central counters accurate but a hop + dependency; token leasing bounds error.
- Fail open/closed chosen per endpoint class, never accidental.
- 429 + Retry-After + limit/remaining/reset headers.
- Metering/billing separate from approximate limiting counters.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
