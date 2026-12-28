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

## Deep dive — derivations, edge cases and decision rules

### The invariant behind the adopt-previous-value rule

Paxos safety rests on one invariant: if a value $v$ has been chosen — accepted by a majority at some ballot — then every higher ballot that reaches the accept phase proposes $v$. The proof is inductive. Consider the first ballot $n$ greater than the ballot at which $v$ was chosen whose proposer might propose something else. Its prepare quorum $Q_1$ and the majority $Q_2$ that accepted $v$ intersect in at least one acceptor, which reports an accepted value with some ballot $n' < n$. The proposer must adopt the value reported with the highest ballot. Suppose that highest reported ballot is $n''$ with value $v' \ne v$. Then $v'$ was accepted at ballot $n''$, and by minimality of $n$ — no ballot between the choosing of $v$ and $n$ proposed a different value — $v'$ must equal $v$, a contradiction. Hence the proposer adopts $v$, completing the induction. Notice what the proof consumes: quorum intersection, acceptor memory of the highest accepted ballot, and the adoption rule. Remove any one and two values can be chosen.

$$
|Q_1 \cap Q_2| \ge |Q_1| + |Q_2| - N > 0 \quad\text{when}\quad |Q_1|, |Q_2| > \frac{N}{2}, \qquad \text{Flexible Paxos: } |Q_1| + |Q_2| > N
$$

Flexible Paxos reads the same inequality more loosely: prepare and accept quorums need only intersect each other, so with $N=5$ a prepare quorum of 4 permits an accept quorum of 2, trading slower leader takeover for faster steady-state decisions.

### Second worked example (hypothetical): duelling proposers and ballot cost

Hypothetical: two proposers, $P$ and $Q$, compete to choose a configuration value among 5 acceptors with 2 ms round trips. $P$ prepares ballot 10 and wins promises from 3 acceptors; before its accept messages land, $Q$ prepares ballot 11, wins promises from 3 acceptors (overlapping $P$'s set), and thereby blocks $P$'s accepts, since those acceptors now reject ballots below 11. $P$ retries at ballot 12 and blocks $Q$ in turn. Each duel cycle costs two round trips, about 4 ms, and chooses nothing. If both retry immediately with deterministic timing, they can livelock indefinitely — safety intact, progress zero. Sensitivity: adding randomised backoff uniform on 0–20 ms makes the probability of repeated collision fall geometrically; with backoff windows doubling per retry (10, 20, 40 ms), expected time to a stable proposer is a few tens of milliseconds. Contrast a stable Multi-Paxos leader: after one prepare phase, each log slot costs a single accept round trip, so at 2 ms per round trip with pipelining of 100 in-flight slots, throughput reaches roughly 50,000 decisions/sec, bounded by acceptor fsync rather than protocol rounds.

### Edge cases and failure analysis

Acceptor state loss is fatal in a specific way: an acceptor that forgets a promise after restart can accept a lower ballot it had promised to reject, potentially letting a second value reach a majority. Hence promises and accepted values must be persisted before replying, and acceptor disks are part of the safety argument. Ballot-number exhaustion and reuse are quieter edges: ballots are usually structured as $(\text{counter}, \text{proposer id})$ pairs, and a proposer that restarts with a reset counter can reissue an old ballot with a different value, breaking the invariant that a ballot names one proposal. Learner gaps are the Multi-Paxos edge: slots can be chosen out of order or left empty by a crashed leader, so a new leader must fill holes with no-ops or previously accepted values before the log prefix is executable.

### Decision rules

Reach for Paxos-family protocols when a small set of decisions — leader identity, configuration, lock ownership — must never diverge, and accept that a stable leader will be engineered around it for liveness. Prefer Raft for a new replicated log unless a specific Paxos property is needed, such as Flexible Paxos quorum asymmetry or leaderless single-decree decisions. Size acceptor sets at 3 or 5; larger sets buy fault tolerance at linear message cost per phase and rarely pay off beyond 5. Persist acceptor state with fsync before every promise or accept reply, and treat any proposal to relax that as a safety change requiring proof, not a performance tweak. Structure ballots as monotonically increasing pairs with proposer identity, persisted across restarts.

### Sources

- [Lamport, "Paxos Made Simple"](https://lamport.azurewebsites.net/pubs/paxos-simple.pdf)
- [ACM record for "Paxos Made Simple" (DOI 10.1145/568425.568433)](https://dl.acm.org/doi/10.1145/568425.568433)## Cheat sheet

- Prepare (promise + report accepted) then Accept; majority intersection gives safety.
- Proposer must re-propose highest-ballot accepted value if any exists.
- Chosen = accepted by a majority. Persist acceptor state before replying.
- Multi-Paxos: stable leader amortises Phase 1, one round trip per entry.
- Safety always; liveness needs partial synchrony and a leader.
