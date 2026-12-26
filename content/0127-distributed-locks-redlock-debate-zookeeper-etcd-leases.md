---
title: Distributed locks: Redlock debate, ZooKeeper/etcd leases
group: 6 · Distributed systems theory
order: 127
---
# Distributed locks: Redlock debate, ZooKeeper/etcd leases

> 6.2 Consensus & coordination · Priority P0

## Definition

A distributed lock grants one holder at a time the right to perform an operation across machines — run a cron job once, update a shared resource, elect a singleton worker. Implementations: consensus-backed locks (ZooKeeper ephemeral nodes, etcd leases with keepalives), and Redis-based Redlock, which acquires locks on a majority of independent Redis instances with a validity window. The central debate: whether a lock without fencing is safe when holders can pause, clocks can skew, and networks can delay.

## Intuition

A lock is only as good as the resource's ability to reject a stale holder. If a process acquires a lock, pauses for a minute (GC, VM migration), and wakes after its lock expired and another holder took over, both may write concurrently. Kleppmann's critique of Redlock makes this concrete: timing assumptions about pauses and clock drift are exactly what distributed systems cannot guarantee. Martin's counter-position is that Redlock is adequate for efficiency locks (avoiding duplicate work) but not correctness locks (protecting invariants). That distinction — efficiency versus correctness — is the frame interviewers want.

## Diagram

```text
Client --SET token NX PX ttl--> Redis x5 (Redlock: majority >=3)
Holder pauses (GC) past TTL -> second holder acquires -> both write!
Safety needs fencing token checked by the resource, or consensus lease
(etcd/ZooKeeper). Redlock: efficiency lock, debated for correctness.
```

## How it works / Formal theory

Redlock: generate a random token; try to `SET key token NX PX ttl` on N=5 independent Redis instances; succeed if a majority (≥3) acquired within a small fraction of the TTL; validity time = TTL − elapsed − clock-drift allowance. Release via Lua script deleting only if the token matches. etcd/ZooKeeper locks: create an ephemeral node / lease with TTL, keepalive to renew; lock loss is detected when the session/lease expires, and a monotonic revision/fencing token can be issued with the lock.

```
Safety requirement for correctness locks:
  holder writes carry fencing token f (strictly increasing per acquisition)
  resource rejects writes with f <= highest f already seen
  => paused ex-holder cannot corrupt state even if it wakes up
Without fencing: safety depends on pause duration < lock TTL and bounded clock skew.
```

Lease-based locks always face the same equation: TTL must exceed worst pause plus clock skew to be safe, yet short TTLs give fast failover. Fencing removes the timing dependence for writes to cooperating resources.

## Worked example (hypothetical)

Hypothetical: a nightly billing job must run once; lock TTL 30 seconds, renewed every 10 seconds, fencing token stored with each batch write. The holder pauses 45 seconds mid-run; its lease expires, a second instance acquires the lock with a higher fencing token and starts billing. The first instance wakes and attempts to write its next batch with the old token; the database rejects it because a higher token has been seen, so customers are not double-billed. Without fencing, both instances bill overlapping accounts. Contrast an efficiency use: a cache warmer lock expiring early causes duplicate warming — wasted CPU, no corruption — where a simple Redis lock is entirely adequate.

## Comparisons & trade-offs

| Approach | Safety basis | Availability | Fencing token | Fits |
| --- | --- | --- | --- | --- |
| etcd lease lock | Consensus (Raft) | Majority of etcd cluster | Revision available | Correctness locks, leader election |
| ZooKeeper ephemeral | Consensus (ZAB) | Majority of ensemble | zxid available | Correctness locks, coordination |
| Redlock (5 Redis) | Majority + timing assumptions | Tolerates 2 Redis down | Not built in | Efficiency locks |
| Single Redis SET NX | One node's state | Single point of failure | No | Best-effort dedupe |
| Database row lock | DB transaction | DB availability | Version column possible | Locks near the data itself |

## Failure modes & traps

- Treating lock expiry as proof the holder stopped; expiry only means others may proceed.
- No fencing token checked at the resource — the paused-holder corruption path.
- Lock TTL shorter than worst-case GC/VM pause, or renewal thread starved by the work it protects.
- Releasing a lock you no longer own (token check omitted), deleting the successor's lock.
- Using a lock where a unique constraint, idempotency key or compare-and-swap would remove the need entirely.

## Interview follow-ups

**Q: Summarise the Redlock debate.** A: Kleppmann: pauses and clock skew break its safety for correctness; Antirez: acceptable for efficiency. Resolution: classify the lock, add fencing for correctness.

**Q: What is a fencing token and who checks it?** A: A monotonically increasing number issued per acquisition, checked by the protected resource on every write; stale holders are rejected.

**Q: Lock holder crashes — how long until progress?** A: Until lease/session TTL expires; shorter TTL fails over faster but risks false expiry during pauses.

**Q: Alternatives to distributed locks?** A: Idempotent operations, unique constraints, CAS/version columns, queue-based single-consumer patterns, consensus-replicated state machines.

**Q: Why majority of independent Redis in Redlock?** A: So one instance crashing or being partitioned does not grant the lock to two holders; intersection of majorities is the safety argument, modulo timing.

When a lock is unavoidable, document its class (efficiency or correctness), TTL, renewal mechanism, fencing-token check, and the behaviour when acquisition fails — queue, skip, or error. Load-test the contention path: a popular lock with naive retry creates a thundering herd against the coordination service. Fairness also matters for queued locks; ZooKeeper sequential nodes and etcd election recipes provide ordering that simple spin-retry locks do not, preventing starvation of unlucky contenders.

## Cheat sheet

- Efficiency lock (avoid duplicate work) ≠ correctness lock (protect invariant).
- Paused holders wake up dangerous; expiry does not stop them.
- Correctness needs fencing tokens checked at the resource.
- etcd/ZooKeeper: consensus-backed, tokens available. Redlock: timing assumptions.
- Prefer constraints/idempotency/CAS when they remove the lock.
