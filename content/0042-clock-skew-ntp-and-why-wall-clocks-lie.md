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

## Cheat sheet

- Wall clocks disagree by ms–s; NTP bounds but never eliminates skew.
- Durations/timeouts: monotonic clock. Ordering: logical clocks or sequences.
- LWW on timestamps loses writes whenever skew > gap between writes.
- Leases need fencing tokens; expiry alone trusts the holder's clock.
- TrueTime-style intervals make uncertainty explicit; most systems should avoid needing it.
