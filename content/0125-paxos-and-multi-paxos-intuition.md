---
title: Paxos and Multi-Paxos intuition
group: 6 · Distributed systems theory
order: 125
---
# Paxos and Multi-Paxos intuition

> 6.2 Consensus & coordination · Priority P1

## Definition

Paxos is a family of consensus protocols (Lamport, 1989/1998) by which a set of acceptors agrees on a single value — or, in Multi-Paxos, a sequence of values forming a replicated log — despite crash failures and asynchronous message delays. Roles: proposers suggest values, acceptors vote, learners learn the chosen value. Safety (never choosing two different values) holds under any timing; liveness (eventually choosing) requires partial synchrony and a stable leader in practice.

## Intuition

Paxos works by ballot numbers: before proposing, a proposer asks a majority of acceptors to promise not to accept older ballots, and learns any value they may already have accepted. If some acceptor already accepted a value, the proposer must re-propose the most recent such value — this single rule is what prevents two different values both winning. Once a majority accepts a value at some ballot, every future proposer will discover it in its prepare phase and be forced to carry it forward.

## Diagram

```text
Proposer --prepare(ballot n)--> Acceptors (majority promise)
Proposer --accept(value)------> Acceptors store if ballot still highest
Learner reads majority: chosen value is the one majority accepted
Multi-Paxos: stable leader skips prepare; log = sequence of instances.
```

## How it works / Formal theory

Phase 1 (Prepare): proposer picks ballot number n (unique, increasing), sends Prepare(n) to acceptors. An acceptor that has not promised a higher ballot replies Promise(n) plus the highest-ballot value it has accepted, if any. Phase 2 (Accept): with promises from a majority, the proposer sends Accept(n, v), where v is the highest-ballot accepted value reported, or its own value if none. Acceptors accept unless they have promised a higher ballot. A value accepted by a majority is chosen.

```
Safety core: any two majorities intersect
  => a later prepare quorum sees any previously chosen value
  => proposer forced to re-propose it => only one value can be chosen
Multi-Paxos: stable leader runs Phase 1 once, then Phase 2 per log slot
  => 1 round trip per entry in steady state
```

Competing proposers can livelock, each preparing higher ballots that invalidate the other's accepts — the duelling-proposers problem — solved practically by electing a single leader (which is where Multi-Paxos converges toward Raft's shape). Fast Paxos, EPaxos and Flexible Paxos relax quorum sizes (e.g. phase-1 and phase-2 quorums need only intersect each other, not both be majorities).

## Worked example (hypothetical)

Hypothetical: five acceptors choosing a leader's identity for term-like slot 100. Proposer A prepares ballot 7, gets promises from 3 acceptors, none has accepted a value, proposes "A", and 3 accept: "A" is chosen. Proposer B, unaware, prepares ballot 9 and contacts acceptors 3, 4, 5; acceptor 3 accepted "A" at ballot 7 and reports it. B must now propose "A", not "B", despite winning the prepare phase. If instead A's accept had reached only 2 acceptors before crashing, B's prepare quorum might include one of them and still be forced to carry "A" forward, or miss both and freely propose "B" — either outcome is safe because "A" was never chosen. Steady-state Multi-Paxos cost: one round trip per decision, e.g. ~1 ms intra-datacentre, so a leader can pipeline thousands of decisions per second.

## Comparisons & trade-offs

| Aspect | Single-decree Paxos | Multi-Paxos | Raft |
| --- | --- | --- | --- |
| Decides | One value | Log sequence | Log sequence |
| Round trips | 2 phases per value | Phase 1 amortised, 1 per entry | 1 per entry (AppendEntries) |
| Leadership | Any proposer | Stable leader assumed | Explicit, term-based |
| Log gaps/conflicts | N/A | Slots may be filled out of order | Leader log is authoritative, no gaps |
| Implementation difficulty | Moderate | High (membership, recovery) | Lower, by design |

## Failure modes & traps

- Believing Paxos needs a leader for safety: safety holds with competing proposers; only progress needs leadership.
- Forgetting acceptors must persist promises/accepted values to disk before replying, or a crash-restart can vote twice and break safety.
- Ballot numbers must be unique and monotonic per proposer; reuse breaks the promise logic.
- Treating "accepted by one acceptor" as chosen; chosen means accepted by a majority.
- Ignoring the engineering around the protocol: membership changes, log compaction, learner catch-up are where production Paxos gets hard (Chubby, Spanner papers).

## Interview follow-ups

**Q: Why must a proposer adopt a previously accepted value?** A: That value may already be chosen by a majority the proposer cannot see; adopting it guarantees only one value is ever chosen.

**Q: Paxos vs 2PC?** A: 2PC blocks if the coordinator crashes mid-commit; Paxos acceptors can elect a new proposer and finish the decision without the original.

**Q: What does Flexible Paxos relax?** A: Phase-1 and phase-2 quorums need only intersect each other; e.g. smaller phase-2 quorums for latency if phase-1 quorums are larger.

**Q: Why is Paxos called hard to implement?** A: The core algorithm is small, but membership, persistence, log management and liveness engineering dominate real systems.

**Q: Where is Paxos used?** A: Google Chubby/Spanner, and Paxos variants underpin many coordination and storage systems; etcd/ZooKeeper use Raft/ZAB relatives instead.

The Paxos literature rewards one careful reading of Lamport's Paxos Made Simple, then the engineering papers: Chubby for coarse-grained locking, Spanner for Paxos groups plus TrueTime, and Flexible Paxos for quorum trade-offs. In interviews, the goal is rarely to reproduce the full protocol; it is to explain majority intersection, the adopt-previous-value rule, and why leadership is a liveness mechanism rather than a safety requirement. Candidates who can also contrast Paxos with two-phase commit's blocking behaviour usually satisfy the depth being probed.

## Cheat sheet

- Prepare (promise + report accepted) then Accept; majority intersection gives safety.
- Proposer must re-propose highest-ballot accepted value if any exists.
- Chosen = accepted by a majority. Persist acceptor state before replying.
- Multi-Paxos: stable leader amortises Phase 1, one round trip per entry.
- Safety always; liveness needs partial synchrony and a leader.
