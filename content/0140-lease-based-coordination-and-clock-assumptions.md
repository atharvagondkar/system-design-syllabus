---
title: Lease-based coordination and clock assumptions
group: 6 · Distributed systems theory
order: 140
---
# Lease-based coordination and clock assumptions

> 6.2 Consensus & coordination · Priority P1

## Definition

A lease is a time-bounded grant of exclusive rights — leadership, lock ownership, cache validity — after which the grant automatically expires unless renewed. Lease-based coordination uses expiry instead of explicit release, so a crashed holder cannot block progress forever. The safety of leases rests on clock assumptions: holder and grantor must agree closely enough on time, and the holder must stop acting before expiry as measured by others, with margins covering clock skew, network delay and process pauses.

## Intuition

Leases convert "is the holder dead?" — unanswerable — into "has enough time passed?", which is answerable if clocks are trustworthy within known bounds. The holder renews periodically; failure to renew (crash, partition, pause) lets others take over after expiry. The danger is the holder that does not know it has lost the lease: paused past expiry, it wakes and acts as if still exclusive. Every lease design is therefore a negotiation between failover speed (short leases) and false-expiry risk (pauses and skew exceeding the lease).

## Diagram

```text
Holder --lease (TTL 10s, renew 3s)--> Coordination service
Holder paused > TTL: lease expires, another holder takes over
Old holder must stop/fence itself: check lease + fencing token on write
Lease safety rests on clock bounds; add margin for skew + pauses.
```

## How it works / Formal theory

Mechanics: grantor records holder and expiry; holder renews at a fraction of TTL (e.g. every TTL/3); holder must cease protected actions by expiry minus a safety margin; successors may acquire after expiry plus margin. Margins must exceed maximum clock skew plus message delay plus pause uncertainty. Fencing tokens remove the clock dependence for writes: each lease grant carries a monotonic epoch checked by the protected resource.

```
Lease safety inequality:
  holder stops by:    expiry - margin
  successor starts:    expiry + margin
  required: margin > max clock skew + max pause overshoot + network delay
Example: TTL 10 s, renew every 3 s, margin 2 s -> failover ~10-12 s after holder death
Read leases (Raft leader lease): leader serves reads without quorum while lease valid;
  followers must not elect before lease expiry -> depends on bounded clock drift.
```

etcd leases, ZooKeeper sessions, Consul sessions, Redis lock TTLs and Raft leader leases are all instances. TrueTime-style bounded-uncertainty clocks shrink required margins; undisciplined NTP across regions widens them.

## Worked example (hypothetical)

Hypothetical: a singleton scheduler holds a 15-second lease, renewing every 5 seconds, fencing epoch checked by the job store. The holder's VM pauses for 20 seconds during host maintenance. Renewals stop; at expiry another instance acquires the lease with a higher epoch and begins scheduling. The paused holder resumes, tries to write job assignments with its old epoch, and the store rejects them; it discovers the loss and stands down. Without fencing, both schedulers assign jobs concurrently for the overlap window. Failover latency: up to 15 seconds from holder death to successor acquisition — acceptable for a scheduler, too slow for a latency-critical leader, where shorter leases (1–2 seconds) with tighter margins and disciplined clocks are used, accepting higher false-expiry risk during pauses.

## Comparisons & trade-offs

| Mechanism | Failover speed | Safety basis | Risk |
| --- | --- | --- | --- |
| Short lease (1–2 s) | Fast | Clock bounds + margins | False expiry during pauses |
| Long lease (30–60 s) | Slow | Larger margins | Long unavailability after crash |
| Lease + fencing token | Lease-bound | Epoch checked at resource | Resource must enforce tokens |
| Consensus leadership (no lease reads) | Election-bound | Quorum intersection | Read latency without lease optimisation |
| Leader lease reads | Fast reads | Bounded clock drift | Skew breaks linearizability |

## Failure modes & traps

- Holder acting until expiry by its own clock while grantor's clock runs ahead; margins omitted.
- Renewal thread starved by application load or GC, causing self-inflicted lease loss.
- No fencing, so a paused ex-holder corrupts state after successor takes over.
- Lease TTL shorter than worst-case pause, guaranteeing periodic dual-holder windows.
- Clock steps (NTP corrections, VM time jumps) invalidating skew assumptions silently.

## Interview follow-ups

**Q: Why leases instead of explicit locks?** A: Crash of the holder cannot deadlock the system; expiry guarantees eventual progress without failure detection certainty.

**Q: What margin does a lease need?** A: More than maximum clock skew plus network delay plus pause overshoot; otherwise dual holders overlap.

**Q: How does fencing change lease safety?** A: Writes carry monotonic epochs checked at the resource, so stale holders are rejected regardless of clocks.

**Q: Raft leader lease reads — assumption?** A: Bounded clock drift between leader and followers; followers delay elections until lease expiry, leader serves reads meanwhile.

**Q: Renewal failure handling?** A: Holder must stop protected actions when renewal cannot be confirmed within the margin, not when expiry is reached.

Lease management at scale needs care with renewal load: thousands of lease holders renewing against a coordination service create steady write traffic, and synchronised renewals after an outage create thundering herds. Jittered renewal, lease coalescing (one lease covering many resources), and watch-based notification instead of polling all help. etcd's lease design, where one lease can attach to many keys and keepalive is a lightweight stream, exists precisely for this pattern. Capacity-plan the coordination service for renewal traffic plus failover bursts, not just steady-state reads.

## Cheat sheet

- Lease = time-bounded exclusive grant; expiry replaces failure detection.
- Margin > skew + delay + pause overshoot, or dual holders result.
- Fencing tokens make write safety clock-independent.
- Short leases fail over fast, expire falsely; long leases the reverse.
