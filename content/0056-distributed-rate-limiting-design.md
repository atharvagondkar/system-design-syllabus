---
title: Distributed rate limiting design
group: 3 · Load balancing & traffic
order: 56
---

# Distributed rate limiting design

## Definition

Distributed rate limiting enforces a limit consistently when requests for the same client land on many gateway/service instances. The naive centralised design — every request increments a counter in Redis — is accurate but adds a network round-trip and a hot-key bottleneck to the request path. Production designs trade exactness for latency and availability: local token buckets with periodic synchronisation, sharded counters, lease/token batching where instances borrow chunks of quota, or approximate algorithms that bound over-admission.

## Intuition

The problem is a shared allowance with many spenders who cannot constantly phone home. If every purchase needs central approval, the approval desk becomes the bottleneck and its failure stops all spending. If each spender keeps a local ledger and reconciles periodically, spending is fast and survives desk outages, but the total can overshoot between reconciliations. Distributed rate limiting is choosing how much overshoot, for how long, in exchange for latency and availability.

## Diagram

```text
Gateways xN --check--> Central limiter (Redis Lua, sharded)
   exact, but +latency and a hard dependency on every request
Gateways xN --borrow token leases--> Central limiter
   local spend until lease runs out; approximate, survives blips
Hot tenant key: shard/split counters, local aggregation.
```

## How it works / Formal theory

Centralised counters: a Redis Lua script atomically refills and decrements a token bucket per key — exact, simple, and fine up to high rates if keys are sharded across a Redis cluster. Costs: +0.5–2 ms per request in-region, a hard dependency (fail open or closed?), and hot keys when one tenant is huge (a single key's operations serialise on one Redis shard; a tenant at 100,000 requests/s can saturate it). Mitigations include splitting hot keys into sub-counters summed approximately, or moving the hottest tenants to dedicated limiters.

Local-with-sync designs bound error by sync interval and instance count. If 50 gateway instances each enforce a local limit of L/50, balance is perfect only if traffic distributes evenly; if one instance gets half the traffic, its clients are throttled early. Token leasing improves this: instances borrow batches of, say, 100 tokens from the central store and spend locally, returning unused tokens on expiry; central operations drop 100×, and worst-case over-admission is bounded by tokens leased but unused during a partition. Gossip/CRDT counters converge eventually with similar bounded error. The right error tolerance depends on purpose: billing quotas need accuracy, overload protection needs speed and fail-open behaviour.

Failure policy must be explicit. If the limiter store is down: fail open (allow traffic, risk overload) for availability-critical paths with backend concurrency limits as backstop; fail closed (reject) for abuse-sensitive or costly endpoints. Also design key cardinality: per-IP limiting at internet scale means millions of keys with TTLs; memory = keys × state size, and eviction of idle keys must not reset an attacker's budget usefully. Clock handling for refill should use monotonic time locally and tolerate skew in shared state.

```text
central_ops = request_rate (exact) vs request_rate / lease_batch (leasing)
worst_over_admission ≈ instances x local_burst (unsynced) or leased_unused_tokens
redis_state ≈ active_keys x ~100B; hot key throughput caps one shard
```

```text
Gateways (x50) ──borrow 100-token leases──▶ Redis buckets per tenant
     └─ spend locally, refill by lease; sync error bounded by batch size
```

## Worked example

Hypothetical: 60 gateway instances front an API doing 300,000 requests/s. A central Redis check per request means 300,000 Lua executions/s — feasible sharded, but adds about 1 ms p50 and makes Redis availability part of every request's availability; one hot tenant at 80,000 requests/s concentrates on a single shard. Switching to leases of 200 tokens: central operations fall to about 1,500/s, added latency drops to near zero for most requests, and worst-case over-admission during a network partition is bounded by outstanding leases — roughly 60 instances × 200 = 12,000 tokens for a hot tenant, about 0.15 s of its quota. For overload protection that error is irrelevant; for a billing-grade quota the team keeps centralised counting only on the small set of metered endpoints.

## Comparisons & trade-offs

| Design | Accuracy | Added latency | Store load | Failure behaviour |
|---|---|---|---|---|
| Central Redis per request | Exact | 0.5–2 ms | = request rate | Fail open/closed decision critical |
| Local buckets, static split | Poor under skew | ~0 | None | Fully available, unfair |
| Token leasing/batching | Bounded error | ~0 amortised | rate/batch | Degrades to local spending |
| Gossip/CRDT counters | Eventual, bounded | ~0 | Background sync | Available, converges after heal |
| Sharded hot-key counters | Approximate sum | 0.5–2 ms | Spread across shards | Same as central, less hot-spotting |

## Failure modes & traps

- Centralised check on every request with no fail-open/closed decision, discovered during the first Redis outage.
- Static per-instance limit splitting that throttles clients unlucky enough to land on a busy instance.
- Hot tenant keys serialising on one Redis shard while the rest of the cluster idles.
- Unbounded key cardinality (per-IP with no TTL) exhausting limiter memory during a bot flood — the attack disables the defence.
- Exactness theatre: paying latency for perfect counts on a safety limit where 5% error is harmless.

## Interview follow-ups

**Q: How accurate does a distributed limiter need to be?**

Match the purpose: overload protection tolerates percent-level error and wants speed; contractual quotas and billing need near-exact counts and can pay a central round-trip on metered paths.

**Q: Fail open or fail closed when the store is down?**

Fail open with backend concurrency limits as backstop for availability paths; fail closed for expensive/abuse-prone endpoints. Decide per route in advance and alarm either way.

**Q: How do you handle one tenant at 100k requests/s?**

Lease tokens in batches to gateways, split the counter across shards with approximate summation, or give the tenant a dedicated limiter. A single hot key is the bottleneck to design around.

**Q: Local buckets with periodic sync — how bad is the error?**

Bounded by sync interval × aggregate rate and instance skew. With 1 s sync and even distribution, error is small; under skewed routing, fairness suffers more than total accuracy.

**Q: How do you test limiter behaviour under partition?**

Chaos-test store unavailability and instance isolation, measuring over-admission against the bound you designed for, and verify fail-open/closed behaviour per route.

## Cheat sheet

- Exact central counting costs latency, store load, and a hard dependency.
- Token leasing: central ops ÷ batch size, error bounded by outstanding leases.
- Hot keys serialise on one shard; split or lease around them.
- Fail open vs closed is a per-route product decision, made in advance.
- Bound key cardinality with TTLs or the defence becomes the outage.
