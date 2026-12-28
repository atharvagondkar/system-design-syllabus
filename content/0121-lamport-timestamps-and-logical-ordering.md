---
title: Lamport timestamps and logical ordering
group: 6 · Distributed systems theory
order: 121
---
# Lamport timestamps and logical ordering

> 6.1 Consistency & CAP · Priority P2

## Definition

A Lamport timestamp is a single logical counter per process respecting causality: if event *a* happens before *b*, then `L(a) < L(b)`. Processes increment the counter per event, attach it to messages, and on receipt set it to `max(local, received) + 1`. This gives a causality-consistent numbering with O(1) metadata, but the converse fails: `L(a) < L(b)` does not imply *a* caused *b* — they may be concurrent.

## Intuition

It numbers events so a reply always outranks the message it answers, without claiming to know the true interleaving of independent conversations. Unrelated events still get some order (ties broken by process ID), but that order is an arbitrary consistent choice, not a discovered fact. That suffices for algorithms needing *some* causality-respecting order — mutual exclusion, snapshots, log ordering — and not for detecting write conflicts.

## Diagram

```text
Process A: event a1 (t=1) --message--> Process B: event b1 (t=2)
Rule: local event t++; send carries t; receive t=max(local,msg)+1
a happens-before b  =>  ts(a) < ts(b). Converse false: concurrent
events can have any ts order. Total order: tie-break by process id.
```

## How it works / Formal theory

```
Rules (Lamport, 1978):
  local event:        C = C + 1; timestamp = C
  send:               attach C
  receive timestamp t: C = max(C, t) + 1
Guarantee: a -> b  =>  L(a) < L(b).   Converse: false.
Total order: sort by (L, process_id).
```

Happens-before is program order within a process, send-before-receive across processes, and transitivity. Lamport's condition is necessary but not sufficient for causality — precisely the gap vector clocks close at O(N) cost. Hybrid logical clocks (HLC) add a physical component, preserving causality while staying near wall time; CockroachDB uses them for MVCC timestamps. The same monotone-numbering idea appears as WAL LSNs and Kafka offsets within a partition.

Lamport's 1978 paper did more than define the clock: it defined the happens-before relation that the whole field still uses, and showed how to build a total order consistent with it for distributed mutual exclusion. That total-order construction is the ancestor of log-ordering designs: if every participant can agree an ordering that respects causality, state machines can replay the same sequence and converge. Raft and Paxos solve the harder version where participants also fail and the order must be agreed despite crashes, but the logical-clock intuition — sequence numbers instead of wall time — carries straight through.

Practical systems often blend logical and physical time rather than choosing. Hybrid logical clocks keep timestamps close to wall time for human debugging, TTLs and range queries, while the logical component preserves causal order when physical clocks skew. The design question is always which guarantee the timestamp must carry: causality for correctness, approximate wall time for operability, or both. Lamport timestamps answer the first with the least possible machinery, which is why they remain the right teaching starting point and a legitimate production tool in narrow roles.

## Worked example (hypothetical)

Hypothetical: services P1, P2, P3. P1 sends at C=1. P2 receives (C was 0) → max(0,1)+1 = 2, does two local events (3, 4), sends to P3 with 4. P3's counter was already 10 from unrelated work; on receipt it becomes max(10,4)+1 = 11. Meanwhile P1 does a local event at C=2, concurrent with P2's events at 3 and 4. Timestamp comparison says P1's event precedes P2's, yet neither caused the other. For conflict detection that false ordering could discard P1's update; for a replayable global log, ordering by (timestamp, process ID) is fine and costs 8 bytes per event instead of a counter vector.

## Comparisons & trade-offs

| Clock | Metadata | Detects concurrency | Tracks wall time | Typical use |
| --- | --- | --- | --- | --- |
| Lamport | 1 counter | No | No | Mutual exclusion, ordering, LSNs |
| Vector clock | N counters | Yes | No | Conflict detection, causal delivery |
| Hybrid logical clock | Physical + counter | No | Approximately | Distributed MVCC timestamps |
| Wall clock (NTP) | Timestamp | No | Yes, with skew | Display times, TTLs, leases with margin |

## Failure modes & traps

- Reading `L(a) < L(b)` as proof a caused b — the most common error.
- Using Lamport timestamps for last-write-wins; concurrent writes are silently ordered and one is lost.
- Forgetting the +1 on receive, giving a reply its cause's timestamp.
- 32-bit counters overflow after ~4.3 billion events; 64-bit is effectively unbounded.
- Comparing timestamps from systems never linked by message exchange.

## Interview follow-ups

**Q: Why not wall clocks?** A: Skew and NTP steps can timestamp a reply before its cause; logical clocks guarantee causal order regardless.

**Q: Lamport vs vector clock in one sentence?** A: One counter and a causality-respecting order but no concurrency detection, versus N counters with exact detection.

**Q: Production sightings?** A: WAL LSNs, Kafka partition offsets, Raft log indices — monotone numbering of one ordered stream.

**Q: What does HLC add?** A: A physical component within bounded skew, so timestamps approximate wall time while respecting causality.

**Q: Causal consistency from Lamport alone?** A: Not precisely; delivery needs dependency information — vectors or dependency lists are standard.

One more production echo: database change-data-capture streams, event logs and replication protocols all assign monotone sequence numbers per stream, and consumers use them for ordering, deduplication and resume positions. Those sequence numbers are Lamport-style logical time scoped to one stream. The moment multiple streams must be merged, the single-counter trick stops being sufficient and systems reach for hybrid clocks, vector metadata, or a single sequencing bottleneck. Recognising which regime a design is in — one stream or many — prevents a whole class of ordering bugs.

## Deep dive — derivations, edge cases and decision rules

### Why the update rule is forced

Let $C_i$ be process $i$'s counter and $L(e)$ the timestamp assigned to event $e$. Two constraints must hold simultaneously: program order requires $L$ to increase along each process, and message order requires a receive event to exceed its send. The receive rule is not an arbitrary convention; it is the pointwise smallest update satisfying both. If the receiver's counter before receipt is $c$ and the message carries $t$, the receive event must receive a value strictly greater than $c$ (its own past) and strictly greater than $t$ (the sender's past), so the minimum feasible integer is $\max(c,t)+1$. Any smaller choice violates one constraint, and any larger choice wastes ordering information by inflating the counter without recording extra causality. Induction over a causal chain $e_1 \rightarrow e_2 \rightarrow \cdots \rightarrow e_k$ then gives strict increase at every hop, whether the hop is local or a message, which proves $a \rightarrow b \Rightarrow L(a) < L(b)$. The converse fails constructively: two processes that never communicate can assign any relative values, so timestamp order carries no evidence about causation between them.

$$
L(\text{receive}) = \max(C_{\text{local}},\, t_{\text{msg}}) + 1, \qquad a \rightarrow b \;\Rightarrow\; L(a) < L(b), \qquad L(a) < L(b) \;\not\Rightarrow\; a \rightarrow b
$$

The total order obtained by sorting on $(L, \text{process id})$ is one linear extension of the partial order. Algorithms such as Lamport's mutual exclusion are correct for *any* such extension, which is exactly why they work; algorithms that interpret the extension as discovered truth, such as last-write-wins conflict resolution, are wrong for the same reason.

### Second worked example (hypothetical): counter inflation under a hot sender

Hypothetical: a telemetry gateway $G$ emits 50,000 events per second while 200 edge collectors each emit 10 events per second and periodically send summaries to $G$. After one hour $G$'s counter is near $1.8 \times 10^8$, while a collector that has only exchanged a few messages sits near $3.6 \times 10^4$. When $G$ broadcasts a configuration message stamped $1.8 \times 10^8$, every collector jumps its counter to that value on receipt, even though almost none of $G$'s events causally precede the collector's own work. The damage is not correctness of causal order but interpretability and headroom: with a 32-bit counter, $G$ at 50,000 events/sec exhausts $2^{32}$ in about 23.9 hours, and once collectors adopt $G$'s inflated values they inherit that deadline. Switching to 64-bit counters pushes exhaustion to roughly $5.8$ million years at the same rate, which is why counter width, not algorithm choice, is the operative fix. A hybrid logical clock would instead keep the physical component near wall time and use the logical part only to break ties within the same millisecond, avoiding magnitude capture by the busiest process.

### Edge cases and failure analysis

Counter reset is the sharpest edge case: a process that restarts with $C=0$ and the same identity can emit timestamps smaller than its own pre-crash events, breaking program order as observed by peers. The fix is to persist the counter, or to pair it with an incarnation number so timestamps compare lexicographically as $(\text{incarnation}, C)$.

### Decision rules

Use plain Lamport timestamps when one causality-respecting order suffices and concurrency detection is unnecessary: mutual exclusion, snapshot markers, single-stream sequencing. Require 64-bit counters whenever the event rate exceeds about 1,000/sec, since 32-bit space then lasts under 50 days even before inflation from peers. Add an incarnation or epoch component whenever processes restart with stable identities. Move to vector clocks the moment the question becomes "did these two writes conflict?", and to hybrid logical clocks when timestamps must also serve TTLs, range scans, or human debugging within a bounded skew such as 500 ms. Never use Lamport order to discard a concurrent write; if discarding is the policy, name it explicitly as arbitrary-winner resolution and measure how often the discarded write was concurrent rather than causally superseded.

### Sources

- [Lamport, "Time, Clocks, and the Ordering of Events in a Distributed System"](https://lamport.azurewebsites.net/pubs/time-clocks.pdf)
- [ACM record for the same paper (DOI 10.1145/359545.359563)](https://dl.acm.org/doi/10.1145/359545.359563)## Cheat sheet

- Increment locally; on receive `C = max(C, t) + 1`.
- `a → b ⇒ L(a) < L(b)`; converse false.
- Total order via `(timestamp, process_id)`; O(1) metadata.
- Cannot detect conflicts — use vector clocks. HLC adds physical time.
