---
title: Clock skew, NTP and why wall clocks lie
group: 2 · Fundamentals
order: 42
---

# Clock skew, NTP and why wall clocks lie

## Definition

Clock skew is the difference between clocks on different machines; clock drift is the rate at which a clock gains or loses time. NTP (Network Time Protocol) disciplines machine clocks toward UTC by exchanging timestamped packets with time servers, typically achieving millisecond accuracy on a LAN and tens of milliseconds over the internet — but never perfect agreement. Wall clocks can also step backwards or forwards when corrected, leap seconds are smeared or inserted, and virtual machines pause. Any design that assumes two machines agree on 'now', or that timestamps order events correctly, is built on sand.

## Intuition

Two wristwatches set from the same radio signal still disagree by a second within days, and neither wearer knows which is right. Distributed systems have the same problem at millisecond scale, except the disagreements silently corrupt ordering, lease expiry, and last-writer-wins conflict resolution. The safe habit is to treat wall-clock time as an approximate label for humans, and use logical clocks, monotonic clocks, or a single sequencing authority for correctness.

## Diagram

```text
Node A clock: 12:00:00.400        Node B clock: 12:00:00.000
   write x=1 (ts .400)               write x=2 (ts .000, later in real time)
Last-writer-wins picks x=1: wrong. NTP bounds skew, never removes it.
Use logical clocks / versions for ordering; TrueTime = interval + wait.
```

## How it works / Formal theory

NTP estimates offset using four timestamps from a client-server exchange, assuming symmetric network delay; asymmetric routing directly becomes offset error. Chrony and systemd-timesyncd typically hold a healthy server within 1–10 ms of true time; a congested or virtualised host can be off by hundreds of milliseconds, and a misconfigured one by minutes. Monotonic clocks (CLOCK_MONOTONIC, System.nanoTime, performance.now) never step backwards and are the correct tool for measuring durations, timeouts, and TTLs within one machine — but they have arbitrary epochs and cannot be compared across machines.

Where cross-machine time is unavoidable, design with explicit uncertainty. Google Spanner's TrueTime exposes time as an interval [earliest, latest] with a bounded error ε (a few milliseconds, using GPS and atomic clocks), and commits wait out the uncertainty to guarantee external consistency. Lease-based coordination must assume the holder's clock may run fast: a lease granted for 10 s by a server whose clock is 2 s behind the holder's can be violated in real time, which is why fencing tokens — monotonically increasing numbers checked by the resource — are required rather than trusting expiry alone. Last-writer-wins on wall timestamps silently discards the truly later write whenever skew exceeds the gap between writes.

Practical rules: order events with Lamport timestamps, vector clocks, or database sequence numbers; generate IDs with embedded time (Snowflake/ULID) only for rough sortability, tolerating small inversions; validate token expiry with a skew allowance (some JWT libraries/configurations allow a leeway such as 30–60 s — check yours); and alert on NTP offset as a production signal, because large skew is often the first symptom of a sick host.

```text
ntp_offset ≈ ((t2 - t1) + (t3 - t4)) / 2   (assumes symmetric delay)
truetime: now ∈ [earliest, latest], commit waits until latest passes
safe_lease > max_skew + max_pause + network_delay
```

```text
Machine A clock: 10:00:00.000      Machine B clock: 10:00:00.250 (250 ms fast)
A writes x=1 at its t=100 ──▶ B writes x=2 at its t=150 ──▶ LWW keeps x=2 even if A wrote later in real time
```

## Worked example

Hypothetical: two app servers write profile updates with last-writer-wins on millisecond timestamps. Server B's clock is 400 ms fast after a VM live-migration. A user updates their name via B, then 100 ms later (real time) corrects a typo via A. A's timestamp is roughly 300 ms smaller than B's, so LWW keeps the typo version and discards the correction — a data-loss bug with no error anywhere. Fixes in order of strength: use a per-record version counter incremented atomically in the database (correct regardless of clocks), use hybrid logical clocks that combine physical time with a counter and never go backwards, or accept LWW only where losing a sub-second race is genuinely harmless and skew is monitored below that threshold.

## Comparisons & trade-offs

| Need | Safe tool | Unsafe habit |
|---|---|---|
| Measure duration/timeout | Monotonic clock | Wall clock subtraction |
| Order events across machines | Logical/vector clocks, sequences | Comparing timestamps |
| Lease/lock expiry | Fencing tokens + generous TTL | Trusting holder's clock |
| Roughly sortable IDs | Snowflake/ULID with tolerance | Assuming strict time order |
| Token expiry checks | Expiry + skew leeway (30–60 s) | Exact-second comparison |

## Failure modes & traps

- Sorting a merged event log by timestamp from many hosts produces a plausible but wrong order whenever skew exceeds inter-event gaps.
- Cache TTLs and token expiry computed on one machine and checked on another inherit the full skew as early/late expiry.
- A clock stepping backwards breaks code that assumes time.sleep or deadlines computed from wall time behave monotonically.
- Leap-second handling differs by provider (smearing vs insertion), so timestamps around midnight UTC on those dates disagree by design.
- Ignoring NTP health: a host minutes out of sync will corrupt LWW data, reject valid tokens, and break TLS certificate validation windows.

## Interview follow-ups

**Q: How accurate is NTP in practice?**

Single-digit milliseconds on a healthy LAN, 10–50 ms typical over the internet, worse under congestion or virtualisation. Design for the tail, not the median, and monitor offset per host.

**Q: Why do leases need fencing tokens if clocks are synced?**

Because sync is approximate and processes pause (GC, VM suspension). A holder can wake after its lease expired believing it still owns the resource; the fencing token lets the resource reject stale holders regardless of anyone's clock.

**Q: When is wall-clock ordering acceptable?**

For display, approximate analytics bucketing, and ID sortability where small inversions are harmless. Not for correctness decisions like conflict resolution or exactly-once claims.

**Q: What is a hybrid logical clock?**

A timestamp combining physical time with a logical counter: it tracks wall time closely, never goes backwards, and preserves causality — if A happens-before B, HLC(A) < HLC(B). Used by CockroachDB and others.

**Q: How do you debug a suspected skew bug?**

Compare NTP offset metrics across the involved hosts at the incident time, look for timestamp inversions in logs, and check for VM migrations or leap events. Then remove the correctness dependency on wall time.

## Deep dive — derivations, edge cases and decision rules

NTP's offset estimate can be derived from four timestamps. The client sends at $t_1$ by its clock, the server receives at $t_2$ and replies at $t_3$ by its clock, and the client receives at $t_4$. If forward and reverse network delays are $d_f$ and $d_r$, the estimated offset contains an error of $(d_f-d_r)/2$; asymmetry, not raw round-trip time, is the irreducible term. A path that queues 40 ms in one direction and 4 ms in the other therefore biases the estimate by 18 ms even with perfect clocks at both ends. NTP mitigates this with multiple servers, filtering of samples, and disciplining frequency as well as phase, but it cannot distinguish a genuinely fast clock from a persistently asymmetric route. Drift adds a second term: a crystal running 20 parts per million fast gains about 1.7 seconds per day if undisciplined, so the correction loop matters as much as any single measurement.

$$\hat{\theta} = \frac{(t_2-t_1)+(t_3-t_4)}{2}, \qquad \text{error} \approx \frac{d_f-d_r}{2} + \text{drift} \times \text{age}$$

For correctness arguments, replace a point estimate of now with an interval. If a node's clock is known to be within $\epsilon$ of true time, an event stamped $t$ occurred somewhere in $[t-\epsilon, t+\epsilon]$. Two events can be ordered by timestamp only when their intervals do not overlap, which requires a separation greater than $2\epsilon$. This is the logic Spanner's TrueTime makes explicit: commit timestamps are chosen from the interval and the system waits until the interval has passed, converting uncertainty into a small, visible latency cost. Systems without that machinery must either accept ambiguous ordering or obtain order from a sequencer, a consensus log, or causal metadata such as vector clocks and hybrid logical clocks.

**Hypothetical sensitivity analysis.** Imagine a lease service granting 5-second leases, with measured NTP offset usually under 5 ms but a p99.9 offset of 800 ms during virtual-machine migrations. Designing to the median suggests a safety margin of a few milliseconds; designing to the tail says the lease must exceed roughly 1.6 seconds of combined holder and grantor error before pauses are even considered. If the holder can also stop for a 3-second garbage-collection pause, a 5-second lease is unsafe no matter how good NTP looks on a dashboard, because the holder may wake believing it still owns the resource after another node has taken over. Shortening the lease to 1 second for faster failover makes the arithmetic worse, not better: failover speed is being bought with correctness. The robust fix is a fencing token checked by the storage layer, after which the lease duration becomes an availability and failover-latency choice rather than the sole correctness mechanism. Sensitivity to $\epsilon$ is similarly sharp for last-writer-wins: with writes arriving 50 ms apart on different nodes, 10 ms skew rarely inverts them, while 200 ms skew inverts most cross-node pairs.

Edge cases include clocks stepping rather than slewing, which can make a monotonic-looking deadline computed from wall time jump; suspended laptops and paused containers resuming with stale time; leap-second smearing that makes two providers disagree by design around the event; and timestamp-based IDs whose embedded milliseconds go backwards on one node, breaking sort order within that node's own output. Time-zone and calendar errors are a separate family, but they compound skew bugs when expiry is stored as a local timestamp without offset. Certificate validation, JWT expiry, and signed-URL expiry all inherit skew directly, which is why small leeway values exist and why a host minutes out of sync fails in several unrelated-looking ways at once.

Decision rules: use monotonic clocks for durations, timeouts, and rate limiting inside one process; use logical or hybrid clocks, versions, or a single writer for ordering; and use wall time only where an error of the measured p99.9 offset is harmless. Monitor NTP offset and root dispersion per host and page on sustained offset beyond a threshold such as 100–250 ms for latency-sensitive fleets, well before it reaches lease or token-expiry scales. If a design requires cross-machine time agreement tighter than a few milliseconds, state the required $\epsilon$, how it is measured, and what happens when the bound is violated; if nobody can answer, the design does not yet have a time model.

### Sources

- [RFC 5905: Network Time Protocol Version 4](https://www.rfc-editor.org/rfc/rfc5905)
- [Spanner: Google's Globally-Distributed Database (OSDI 2012)](https://static.googleusercontent.com/media/research.google.com/en//archive/spanner-osdi2012.pdf)

## Cheat sheet

- Wall clocks disagree by ms–s; NTP bounds but never eliminates skew.
- Durations/timeouts: monotonic clock. Ordering: logical clocks or sequences.
- LWW on timestamps loses writes whenever skew > gap between writes.
- Leases need fencing tokens; expiry alone trusts the holder's clock.
- TrueTime-style intervals make uncertainty explicit; most systems should avoid needing it.
