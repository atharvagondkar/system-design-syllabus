---
title: FLP impossibility and partial synchrony intuition
group: 6 · Distributed systems theory
order: 139
---
# FLP impossibility and partial synchrony intuition

> 6.2 Consensus & coordination · Priority P2

## Definition

The FLP impossibility result (Fischer, Lynch, Paterson, 1985) proves that in a fully asynchronous system where even one process may crash, no deterministic consensus protocol can guarantee termination — agreement on a value within bounded time — while preserving safety. Partial synchrony is the standard escape: the system is asynchronous most of the time but eventually messages arrive within some bound (or eventually a leader can communicate with a majority), under which consensus protocols like Paxos and Raft guarantee safety always and liveness eventually.

## Intuition

The adversary in FLP's proof controls message timing. Whenever the protocol is about to decide, the adversary delays the one critical message, keeping the system in a bivalent state where either decision remains possible. Because a slow process is indistinguishable from a crashed one, no participant can safely force a decision, and the adversary can postpone decision forever. Real networks are not fully asynchronous forever — messages usually arrive quickly — so protocols bet on eventual timeliness: they never decide wrongly, and they decide promptly once the network behaves.

## Diagram

```text
Async network + even 1 crash: no deterministic consensus algorithm
can guarantee termination (FLP). Practice: timeouts + randomised
election timeouts (Raft) assume partial synchrony: messages eventually
arrive within bounds. Safety always; liveness when network behaves.
```

## How it works / Formal theory

FLP model: asynchronous message passing, no clocks/timeouts assumptions, one crash fault, deterministic protocol. Result: no protocol guarantees consensus termination. Escapes used in practice: partial synchrony (Dwork–Lynch–Stockmeyer: unknown bound Δ on message delay, or GST — global stabilisation time — after which bounds hold); failure detectors (eventually accurate suspicion, Chandra–Toueg); randomisation (Ben-Or: coin flips break bivalence with probability 1). Paxos/Raft embody partial synchrony: safety under all timing, liveness once a stable leader can exchange messages with a majority within election timeouts.

```
Safety:    never decide two different values  -- holds even asynchronously
Liveness:  eventually decide                  -- needs partial synchrony /
                                                  failure detectors / randomisation
Practical translation: timeouts and elections are liveness mechanisms;
  correctness must never depend on timeout accuracy.
```

This is why lease-based safety that depends on clock bounds is qualitatively different from quorum-based safety: the latter survives arbitrary delays, merely pausing; the former can violate safety when timing assumptions break.

## Worked example (hypothetical)

Hypothetical: a 3-node Raft cluster during a network incident where messages between nodes take 10 seconds, election timeout 300 ms. Nodes repeatedly start elections, terms climb into the thousands, no leader stabilises long enough to commit — the system is unavailable for writes but never inconsistent: no two leaders commit conflicting entries, because majority intersection holds regardless of timing. When latency recovers to 1 ms, an election completes in one timeout period and writes resume. Contrast a design where a leader assumes leadership for a fixed 30-second lease based on its local clock and writes to storage without fencing: the same network incident plus clock skew can produce two active writers and corrupted state. FLP's lesson applied: let timing affect availability, never correctness.

## Comparisons & trade-offs

| Model | Assumption | Consensus possible? | Used by |
| --- | --- | --- | --- |
| Fully asynchronous + 1 crash | No timing bounds | No (FLP) | Theoretical baseline |
| Partial synchrony (GST/Δ) | Bounds hold eventually | Yes | Paxos, Raft |
| Failure detectors | Eventually accurate suspicion | Yes | Chandra–Toueg, practical detectors |
| Randomised protocols | Coin flips | Yes, probability 1 | Ben-Or, some BFT |
| Synchronous | Known bounds always | Yes | Rarely realistic across networks |

## Failure modes & traps

- Designing correctness that depends on timeout accuracy (unfenced leases, assumed-dead peers).
- Interpreting FLP as "consensus is impossible" rather than "termination cannot be guaranteed asynchronously".
- Election timeouts so aggressive that normal jitter keeps the system in FLP-like non-termination.
- Forgetting safety/liveness separation when evaluating protocols: ask which holds under arbitrary delay.
- Assuming failure detectors are accurate; practical ones are eventually accurate at best.

## Interview follow-ups

**Q: State FLP precisely.** A: No deterministic protocol guarantees consensus termination in an asynchronous system with even one crash fault.

**Q: How do Raft/Paxos live with FLP?** A: Safety always; liveness under partial synchrony — once a leader can reach a majority within timeouts, progress resumes.

**Q: What breaks bivalence in randomised protocols?** A: Random coin flips make indefinite postponement probability-zero, at the cost of unbounded worst-case rounds.

**Q: Practical design rule from FLP?** A: Timing assumptions may gate availability, never correctness; use quorums/fencing for safety.

**Q: Failure detectors as escape?** A: An eventually perfect detector (accurate suspicion after some point) makes consensus solvable; real detectors approximate it.

FLP also informs how to read vendor claims. A system promising consensus with bounded latency under arbitrary network failure is promising something FLP forbids, unless the bound assumes partial synchrony, randomised protocols, or weaker agreement than consensus. Asking 'what timing assumption makes this liveness claim true?' cuts through marketing quickly. The same question applied to one's own designs — listing every place correctness depends on a timeout, lease or clock bound — is a practical audit technique that finds split-brain risks before production does.

For interviews, FLP is best deployed as a precision tool: state the model, state what is impossible, then name the assumption your design adds to escape it. That sequence shows theoretical grounding without derailing the practical design discussion into impossibility pessimism.

## Deep dive — derivations, edge cases and decision rules

FLP's proof is a bivalence argument. A configuration is bivalent if both decision values remain reachable from it, univalent if only one does. The proof shows an initial bivalent configuration exists (otherwise neighbouring initial configurations differing in one process's input would force a decision that a crash of that process makes indistinguishable), and then that from any bivalent configuration, the adversary — controlling message delivery order — can schedule steps to reach another bivalent configuration, postponing decision forever. The engine of the argument is indistinguishability: delaying one message makes a slow process look crashed, and any step the protocol takes to decide can be deferred by delaying the critical message. Formally, in a fully asynchronous model with even one crash fault, no deterministic protocol satisfies agreement, validity, and termination simultaneously.

The impossibility can be stated compactly as the unsatisfiability of all three properties at once in the asynchronous model:

$$\text{Agreement} \;\land\; \text{Validity} \;\land\; \text{Termination} \quad \text{is impossible with } f \ge 1 \text{ crash faults, deterministically.}$$

Partial synchrony restores termination by adding a timing assumption that safety never relies on: there exists a global stabilisation time (GST) after which message delays are bounded by some $\Delta$, possibly unknown. Protocols then guarantee safety at all times and liveness after GST, with progress latency governed by timeout settings relative to $\Delta$. Randomisation is the other escape: coin flips make indefinite bivalence a probability-zero event, at the cost of unbounded worst-case rounds. Failure detectors formalise the same intuition — an eventually perfect detector, accurate after some point, is sufficient for consensus, and real detectors approximate it with timeouts and suspicion levels.

**Second worked example (hypothetical).** A five-node Raft cluster uses randomised election timeouts uniform in $[150, 300]$ ms. When a leader dies, followers' timers expire at scattered times; the probability that two followers start elections within the same $10$ ms window — risking a split vote — is roughly the chance their timeouts land within $10$ ms of each other. For two uniform draws over a $150$ ms range, $P(|X - Y| < 10\text{ ms}) \approx 1 - (140/150)^2 \approx 13\%$, and with four followers the chance some pair collides is higher, yet split votes merely cost one extra timeout period because re-randomisation decorrelates the next round; expected elections to get a leader stay close to $1$. Sensitivity: narrowing the timeout range to $[150, 160]$ ms makes collisions near-certain and the cluster livelocks through repeated split votes — a self-inflicted FLP-like non-termination despite a healthy network. Widening to $[150, 600]$ ms reduces collisions but stretches worst-case failover toward $600$ ms plus replication time. The design variable is thus a probability distribution over recovery latency, chosen against measured message-delay percentiles, not a single "correct" timeout.

Edge cases: clock-based leases that assume bounded drift reintroduce timing into safety, violating the FLP-derived rule that correctness must survive arbitrary delay; fencing tokens restore safety by moving the check to the resource. Asymmetric partitions — A hears B but not vice versa — break naive failure detectors while quorums still protect safety. Protocols proven under partial synchrony can still stall indefinitely if GST never effectively arrives, for example under sustained congestion where delays exceed every timeout; availability budgets should state the assumed delay bound. Deterministic protocols with leader leases for reads trade exactly this safety margin for latency and must bound clock drift explicitly.

Decision rules: audit every place correctness depends on a timeout, lease, or clock bound; each such place needs fencing, quorum intersection, or a written bounded-drift assumption with monitoring. Set election timeouts from measured p99.9 message delay with a randomised spread at least as wide as the base timeout, and alert on term churn (many elections without commits) as the operational signature of liveness failure. When evaluating vendor claims of bounded-latency consensus under arbitrary failures, ask which assumption — partial synchrony, randomisation, or weaker agreement — makes the claim possible; FLP says one of them must be present.

### Sources

- [Raft consensus site and paper](https://raft.github.io/)
- [Paxos Made Simple (Lamport)](https://lamport.azurewebsites.net/pubs/paxos-simple.pdf)## Cheat sheet

- FLP: async + 1 crash ⇒ no deterministic consensus with guaranteed termination.
- Safety can hold always; liveness needs partial synchrony/failure detectors/randomness.
- Paxos/Raft: safe under any timing, live once network behaves.
- Never let correctness depend on timeout or clock accuracy.
