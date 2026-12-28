---
title: Partially synchronous systems: timing guarantees that degrade under failure
group: 6 · Distributed systems theory
order: 483
---
# Partially synchronous systems: timing guarantees that degrade under failure

> 6.1 Consistency & CAP · Priority medium

## Definition

Partial synchrony is a model of distributed computation describing systems that behave synchronously most of the time but cannot guarantee timing bounds always. In a purely synchronous system, message delays and process speeds have known upper bounds, so a timeout reliably means failure. In a purely asynchronous system, delays are unbounded, so no timeout can distinguish a crashed process from a slow one — the setting of the famous impossibility result for consensus with even one crash fault. A partially synchronous system sits between them: there exist bounds on delay and processing, but they are unknown, or they hold only after some unknown stabilisation time, or they hold for most of the execution and are violated during partitions, overload or garbage-collection pauses.

## Intuition

Consider a team that assumes colleagues reply to messages within an hour. On normal days that assumption lets work flow quickly: if no reply arrives, you reasonably proceed without them. Occasionally someone is travelling or ill and replies after a day. A well-designed process does not collapse or make irreversible mistakes in that case; it may duplicate a little work or wait longer, but it stays correct. A badly designed process either waits forever for certainty or, worse, assumes silence means consent and acts wrongly.

Timeouts in distributed systems play the role of that one-hour rule. They are excellent failure detectors in practice and terrible proofs in theory. Partial synchrony formalises the honest position: use timeouts to make progress, but never let safety — the property that nothing bad happens, such as two leaders committing conflicting writes — depend on a timeout being right.

## How it works / Formal theory

The classic formulation, due to Dwork, Lynch and Stockmeyer, assumes bounds $\Delta$ on message delay and $\Phi$ on relative process speed that either are unknown to the algorithm or take effect only after an unknown global stabilisation time. Consensus algorithms for this model, including Paxos and Raft in practice, guarantee safety unconditionally: at most one value is chosen, logs never diverge in committed entries, regardless of delays. Liveness — that progress eventually happens — is guaranteed only once the system stabilises enough for a leader to communicate with a majority within election timeouts.

Failure detectors capture the same idea: an eventually perfect failure detector may make mistakes for a while but eventually suspects exactly the crashed processes. Leader election with randomised timeouts, as in Raft, exploits partial synchrony: randomised election timers make split votes unlikely, and once one leader can heartbeat a majority faster than their election timers expire, the system makes steady progress. If the network partitions, the minority side cannot elect a leader that commits, preserving safety while sacrificing liveness there — precisely the CAP trade-off expressed in timing language.

Kafka illustrates the pattern outside consensus. With acknowledgements set to all and a minimum in-sync replica count, a producer write is acknowledged only after every in-sync replica has stored it, giving strong durability on the happy path. If replicas fall behind beyond the lag threshold they are removed from the in-sync set; if the set shrinks below the configured minimum, writes with full acknowledgement are rejected rather than silently weakened, unless the operator chooses availability over durability. Timing assumptions — replica lag thresholds, session timeouts, heartbeat intervals — decide who counts as in sync, and those assumptions degrade gracefully: slow replicas are excluded, throughput may dip, but acknowledged data is not lost under the stated configuration.

## Diagram

```text
Normal periods (timing bounds hold)
  delays ~ ms, heartbeats on time
  leader stable, quorum commits fast, Kafka ISR = all replicas
                    |
        partition / overload / long pause
                    v
Degraded periods (bounds violated)
  timeouts fire spuriously, elections churn,
  minority side: safe but not live; ISR shrinks,
  writes rejected or slowed rather than silently unsafe
                    |
        stabilisation (unknown when)
                    v
  bounds hold again -> leader emerges, catch-up, progress resumes
Safety: holds throughout.  Liveness: guaranteed only after stabilisation.
```

## Worked example

Take a hypothetical three-node Raft group with heartbeat interval 50 milliseconds and randomised election timeouts between 300 and 600 milliseconds. On a healthy network with 1-millisecond round trips, the leader heartbeats six times before the earliest possible election timeout, so leadership is stable and commit latency is a few milliseconds. Now suppose a hypothetical garbage-collection pause freezes the leader for 2 seconds. Followers time out, elect a new leader among themselves, and continue committing. When the old leader resumes, it discovers a higher term and steps down; any uncommitted entries it held are overwritten. Safety held throughout; the cost was a brief election and possible client retries.

Capacity reasoning follows. If clients offer 10,000 writes per second and an election plus catch-up takes 1 second, roughly 10,000 writes queue or fail-and-retry during the event. Retry storms can multiply offered load several-fold, so clients need backoff with jitter. For a Kafka-style illustration, assume a partition with three replicas, minimum in-sync replicas of two, and full acknowledgement: one replica can lag or die while writes continue, but a second failure makes writes unavailable rather than unsafe. That is a deliberate, quantified choice of durability over availability, expressed through timing and quorum parameters rather than slogans.

## Comparisons & trade-offs

| Model | Timing assumption | Consensus possible | Practical meaning |
|---|---|---|---|
| Synchronous | Known bounds on delay and speed | Yes, with bounded rounds | Rarely honest in real networks; timeouts prove failure |
| Partially synchronous | Bounds unknown or hold after stabilisation | Yes; safety always, liveness eventually | Paxos, Raft, Kafka ISR; the realistic model |
| Asynchronous | No bounds at all | Impossible with one crash fault (FLP) | Theoretical baseline; explains why timeouts are unavoidable |

## Failure modes & traps

The cardinal trap is letting safety depend on timing: leases without fencing tokens, locks that expire while the holder still acts, or assuming a timed-out request did not execute. A paused process can resume believing it still holds a lease that has been granted elsewhere; fencing tokens checked by the storage layer, or consensus terms, prevent the stale actor from causing harm. Similarly, treating a timeout as proof of failure leads to duplicate side effects when the original request later completes, which is why idempotency keys accompany retries.

## Interview follow-ups

**1. Why can consensus not be solved in a purely asynchronous system?**
With unbounded delays, a slow process is indistinguishable from a crashed one, and the FLP result shows no deterministic algorithm can guarantee termination with even one crash fault. Partial synchrony adds just enough timing structure for liveness while keeping safety unconditional.

**2. In Raft, what depends on timing and what does not?**
Safety — one leader per term, committed entries never lost — holds regardless of delays. Liveness depends on a leader heartbeating a majority within election timeouts, so progress is guaranteed only in stable periods.

**3. How is Kafka's in-sync replica set a partial-synchrony mechanism?**
Replica lag thresholds and session timeouts decide membership using timing. On the happy path, full acknowledgement gives strong durability; under failure the set shrinks and writes slow or are rejected rather than acknowledged unsafely, given suitable minimum in-sync settings.

**4. How do you choose an election or failure-detection timeout?**
Balance detection speed against spurious elections: measure heartbeat round-trip distributions, set timeouts comfortably above high percentiles, randomise to avoid split votes, and add client backoff so elections do not trigger retry storms.

**5. A lease expires while its holder is paused. What prevents corruption?**
Fencing: every action carries a monotonically increasing token, and the resource rejects tokens older than the newest it has seen. The stale holder's writes are refused even though it believes its lease is valid.

## Mastery check

- Define synchronous, asynchronous and partially synchronous models, and place Raft, Paxos and Kafka replication in the right one with justification.
- Explain safety versus liveness in a partition, including what the minority side may and may not do.
- Given heartbeat and election timeout values, reason about spurious elections and client retry load during a pause.
- Describe a design where safety accidentally depends on a timeout, and fix it with fencing or consensus terms.

## Sources

- Arpit Bhayani, distributed-systems post on partially synchronous systems and Kafka — [source post](https://www.linkedin.com/posts/arpitbhayani_if-you-are-trying-to-understand-distributed-activity-7452719709441081344-3ISn)
