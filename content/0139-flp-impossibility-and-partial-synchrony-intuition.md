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

## Cheat sheet

- FLP: async + 1 crash ⇒ no deterministic consensus with guaranteed termination.
- Safety can hold always; liveness needs partial synchrony/failure detectors/randomness.
- Paxos/Raft: safe under any timing, live once network behaves.
- Never let correctness depend on timeout or clock accuracy.
