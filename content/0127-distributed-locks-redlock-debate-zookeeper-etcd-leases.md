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

## Deep dive — derivations, edge cases and decision rules

### The timing inequality every lease lock must satisfy

A lease-based lock is safe for correctness only while a timing inequality holds. Let the lock TTL be $T$, the holder's worst pause (GC, VM stall, scheduling delay) be $p$, clock skew between holder and lock service be $s$, and the time to complete the protected write after waking be $w$. The holder must finish, or reliably discover it has lost the lock, before another holder can act: roughly $p + s + w < T$ measured from the last successful renewal. None of $p$, $s$, or $w$ has a hard bound in general-purpose systems — pauses of tens of seconds occur in production JVMs and virtualised hosts — so the inequality is probabilistic, not guaranteed. Redlock's validity calculation makes the same admission formally: validity $= T - \text{elapsed acquisition time} - \text{drift allowance}$, where the drift allowance assumes bounded clock drift rates. Fencing removes the inequality from the safety argument entirely: the resource accepts a write only if its token exceeds every token seen before, so a holder that wakes after any pause, however long, is rejected by comparison rather than by timing.

$$
\text{lease safety: } p + s + w < T, \qquad \text{Redlock validity} = T - t_{\text{acquire}} - d_{\text{drift}}, \qquad \text{fencing: accept} \iff f > f_{\max}
$$

### Second worked example (hypothetical): choosing TTL for a report generator

Hypothetical: a report generator must run once per hour; a run takes 4 minutes, and duplicate runs waste compute but also overwrite the same output file, so the lock is correctness-flavoured for the file write. Option A: Redis lock, TTL 30 seconds, renewed every 10 seconds. Measured p99.9 GC pause on the fleet is 2 seconds, but the observed maximum over a year is 48 seconds during a host migration. That single event exceeds the 30-second TTL: a second instance acquires the lock, both write the file, and the slower finisher wins regardless of data freshness. Option B: etcd lease, TTL 30 seconds, same renewal, but the file write goes through a metadata service that records the lease revision as a fencing token and rejects writes with older revisions. The 48-second pause now causes a rejected write and a retry, not corruption. Sensitivity: raising TTL to 120 seconds in option A covers the observed 48-second pause but delays failover after a genuine crash to up to 2 minutes and still offers no bound against a 3-minute stall; the probability of corruption falls, never to zero. Option B's cost is one metadata check per write — negligible at hourly cadence — and dependence on etcd availability for lock acquisition.

### Edge cases and failure analysis

Renewal-thread starvation is a self-inflicted edge: if the renewal runs in the same thread pool as the protected work, a CPU-saturated holder stops renewing precisely when it is most active, expiring its own lock mid-operation. Clock jumps break Redlock's drift assumption directly: an NTP step of several seconds on one Redis instance can expire locks early or extend them, and the majority argument does not cover correlated time faults. Releasing without token comparison deletes a successor's lock, converting one holder's expiry into two concurrent holders.

### Decision rules

Classify every lock before choosing technology: efficiency locks (duplicate work is merely wasteful) may use single-Redis or Redlock; correctness locks (duplicate execution corrupts state) require consensus-backed leases plus fencing checked at the resource, or a redesign that removes the lock. Prefer unique constraints, idempotency keys, compare-and-swap, or single-consumer queues whenever they express the requirement directly. Set TTL from measured pause data: at least 10 times p99.9 pause for efficiency locks, with renewal at $T/3$ on a dedicated thread, and alert when renewals fail. Never let TTL tuning substitute for fencing on a correctness lock — if the resource cannot check a token, route writes through a component that can, or accept and document the corruption probability. Verify release paths compare tokens atomically (Lua script or transaction). Load-test contention: if more than about 50 contenders spin on one lock, switch to a queued recipe with backoff and jitter.

### Sources

- [Redis distributed locks documentation](https://redis.io/docs/latest/develop/use/patterns/distributed-locks/)
- [etcd documentation (leases and concurrency recipes)](https://etcd.io/docs/)## Cheat sheet

- Efficiency lock (avoid duplicate work) ≠ correctness lock (protect invariant).
- Paused holders wake up dangerous; expiry does not stop them.
- Correctness needs fencing tokens checked at the resource.
- etcd/ZooKeeper: consensus-backed, tokens available. Redlock: timing assumptions.
- Prefer constraints/idempotency/CAS when they remove the lock.
