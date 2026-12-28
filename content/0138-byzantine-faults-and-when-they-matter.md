---
title: Byzantine faults and when they matter
group: 6 · Distributed systems theory
order: 138
---
# Byzantine faults and when they matter

> 6.2 Consensus & coordination · Priority P2

## Definition

A Byzantine fault is arbitrary, potentially malicious behaviour by a node: lying, sending contradictory messages to different peers, forging data, or colluding — as opposed to crash faults where a node simply stops. Byzantine fault tolerance (BFT) protocols (PBFT, and modern descendants in blockchains and some databases) reach agreement despite up to f Byzantine nodes out of n, requiring n ≥ 3f + 1. The name comes from the Byzantine Generals problem (Lamport, Shostak, Pease, 1982).

## Intuition

Crash faults are honest silence; Byzantine faults are dishonesty. A crashed node sends nothing, so majorities work: 2f+1 nodes tolerate f crashes because any two majorities intersect in a live, honest node. A Byzantine node can tell one peer "commit" and another "abort", so intersection must contain enough honest nodes to outvote lies — hence 3f+1, with quorums of 2f+1 intersecting in at least f+1 nodes, guaranteeing an honest majority in the overlap. Signatures prevent forgery but not equivocation (signing two contradictory statements).

## Diagram

```text
Crash faults: node stops / is slow (usual assumption, quorum f+1 of 2f+1)
Byzantine: node lies, sends conflicting messages (need 3f+1, BFT)
Matters: blockchains, multi-org untrusted systems, some aerospace
Inside one datacentre: crash-fault consensus (Raft/Paxos) suffices.
```

## How it works / Formal theory

PBFT (Castro–Liskov, 1999): client request to primary; primary multicasts pre-prepare; replicas exchange prepare messages (quorum 2f+1), then commit messages (quorum 2f+1), then execute and reply; client waits for f+1 matching replies. View changes replace a faulty primary. Message complexity O(n²) per decision in classic PBFT, which limited scale; modern BFT (HotStuff, used in Diem/Libra lineage) uses threshold signatures and leader-based pipelining for O(n) communication.

```
Crash tolerance:     n >= 2f + 1, quorum f+1 majority
Byzantine tolerance: n >= 3f + 1, quorum 2f+1, intersection >= f+1 (honest majority)
f=1 Byzantine -> n=4 minimum. f=3 -> n=10.
Assumptions: cryptographic signatures, eventual synchrony for liveness (partial synchrony)
```

Where Byzantine faults actually arise: multi-organisation systems with no mutual trust (blockchains, consortium ledgers), adversarial environments, and — the mundane case — software bugs or corrupted state making a node behave arbitrarily rather than crashing cleanly. Within one organisation's datacentre, crash-fault tolerance plus checksums, authentication and monitoring is the standard economic choice.

## Worked example (hypothetical)

Hypothetical: four banks settling shared transactions, none willing to trust another's infrastructure. Tolerating f=1 Byzantine bank requires n ≥ 4 nodes — exactly the consortium size — with quorums of 3. If one bank's node equivocates, signing conflicting settlement batches, the other three still intersect quorums in at least 2 honest nodes and agree on one history; the equivocation is also provable from the two signatures, enabling governance action. Contrast an internal payments database run by one company: Raft with 3–5 nodes, TLS, checksums and audit logs addresses realistic faults (crashes, disk corruption detected by checksums, operator error) at a fraction of BFT's complexity and latency. Choosing BFT internally "for safety" usually buys O(n²) messaging and operational pain against a threat model that access control already covers.

## Comparisons & trade-offs

| Aspect | Crash-fault tolerance (Raft/Paxos) | Byzantine fault tolerance (PBFT/HotStuff) |
| --- | --- | --- |
| Fault model | Nodes stop or are unreachable | Nodes lie, equivocate, collude |
| Nodes for f faults | 2f+1 | 3f+1 |
| Quorum | Majority | 2f+1 |
| Message complexity | O(n) per decision | O(n²) PBFT; O(n) HotStuff with threshold sigs |
| Typical setting | One organisation's infrastructure | Multi-party, adversarial, blockchains |
| Extra machinery | None | Signatures, view change, client reply quorums |

## Failure modes & traps

- Deploying BFT inside one trust domain while neglecting authentication, checksums and backups — the realistic fault sources.
- Forgetting clients need f+1 matching replies; one replica's answer proves nothing.
- Assuming signatures prevent equivocation; they only make it attributable.
- Ignoring liveness assumptions: BFT safety holds asynchronously, progress needs partial synchrony and honest leader rotation.
- Correlated faults: one software bug in identical replicas can make many nodes Byzantine simultaneously, exceeding f.

## Interview follow-ups

**Q: Why 3f+1 and not 2f+1?** A: Quorums of 2f+1 from 3f+1 intersect in f+1 nodes, so at least one honest node — in fact an honest majority of the intersection — prevents conflicting decisions despite f liars.

**Q: When do Byzantine faults matter in practice?** A: Multi-organisation trust boundaries, blockchains, and arbitrary-behaviour bugs; rarely within one company's datacentre.

**Q: PBFT vs HotStuff?** A: HotStuff uses threshold signatures and pipelined leader proposals for linear communication and simpler view changes.

**Q: Does BFT protect against a malicious client?** A: No — it tolerates faulty replicas; client authentication, authorisation and input validation remain necessary.

**Q: Crash fault as special case?** A: Yes; a BFT protocol tolerates crashes too, but pays extra nodes and messages for the stronger model.

A middle ground exists for arbitrary-behaviour bugs without full BFT: checksums and authenticated messages between replicas, deterministic state machines with cross-checking of state hashes, and watchdogs that halt a node whose behaviour diverges. Some storage systems use end-to-end checksums precisely so corrupted data is detected rather than propagated, which covers the realistic 'node lies because its disk or memory is corrupt' case. The interview-ready position is layered: name the threat model, match the mechanism to it, and reserve BFT's 3f+1 cost for genuine multi-party distrust or adversarial exposure.

## Deep dive — derivations, edge cases and decision rules

The $3f+1$ bound is a quorum-intersection derivation. To tolerate $f$ Byzantine nodes among $n$, a quorum of size $q$ must satisfy two conditions: any two quorums intersect in more than $f$ nodes, so the intersection contains an honest node that prevents conflicting decisions, and a quorum must be formable without the $f$ faulty nodes, so $q \le n - f$. Intersection of two quorums has size at least $2q - n$, giving

$$2q - n > f \qquad \text{and} \qquad q \le n - f \;\Rightarrow\; n > 3f,$$

hence $n \ge 3f + 1$ with $q = 2f + 1$. Compare crash tolerance, where faulty nodes are silent: intersection merely needs one live node, yielding $n \ge 2f + 1$. The extra $f$ nodes are the price of liars, and they are not the only price: signatures on every message, client-side reply quorums of $f+1$ matching responses, and view-change protocols that must themselves be Byzantine-proof. Safety holds asynchronously; liveness still needs partial synchrony, because FLP applies to Byzantine protocols too — an honest leader must eventually get messages through within timeouts.

Message complexity separates generations. Classic PBFT exchanges prepare and commit multicasts, $O(n^2)$ authenticated messages per decision. HotStuff-style protocols use threshold signatures to aggregate votes into quorum certificates, reducing communication to $O(n)$ per decision and making view change a leader-rotation rather than a special protocol — the reason modern BFT scales to dozens or hundreds of validators where PBFT strained beyond tens.

**Second worked example (hypothetical).** A supply-chain consortium of $13$ organisations wants to tolerate $f = 4$ malicious or compromised members, so $n = 3(4) + 1 = 13$ exactly, quorums of $9$. Under PBFT, each decision costs roughly $2n(n-1) \approx 312$ prepare/commit messages plus client replies; at $200$ decisions/sec that is about $62{,}000$ signed messages/sec across the network, each requiring signature verification — feasible, but CPU for verification becomes the capacity plan. Sensitivity: growing to $f = 10$ requires $n = 31$ and PBFT messages per decision rise to about $1{,}860$, a sixfold increase for a $2.4\times$ larger consortium, while a threshold-signature design grows roughly linearly, near $60$ messages per decision. The governance sensitivity matters more: if three members run the same cloud provider and one runs compromised software, correlated faults can exceed $f$ without any member being malicious, so diversity of implementation and hosting is part of the fault budget, not an operational nicety.

Checkpointing and state transfer deserve mention because a recovering replica must obtain state it can trust: it collects matching state digests from $f+1$ replicas before accepting a snapshot, applying the same reply-quorum logic as clients. Garbage collection of old messages likewise waits for stable checkpoints agreed by a quorum, since a Byzantine node may otherwise trick honest nodes into discarding evidence needed for view changes.

Edge cases: equivocation is attributable but not preventable — signatures prove a node signed two conflicting statements, enabling slashing or expulsion after the fact. A Byzantine primary can censor or delay particular clients while remaining protocol-compliant; leader rotation and client complaints to all replicas mitigate, not eliminate, this. Key compromise converts an honest node into a Byzantine one instantly, so key rotation and hardware-backed keys belong in the threat model. Finally, BFT protects agreement among replicas, not input validity: garbage transactions agreed by honest nodes are still garbage.

Decision rules: adopt BFT only across genuine trust boundaries — multiple organisations, adversarial exposure, or regulatory requirements for non-repudiation — and size $f$ from a written adversary model including correlated failures. Inside one organisation, spend the same budget on crash-tolerant consensus plus authentication, checksums, audit logs, and backups. If $n$ must exceed roughly $20$–$30$, choose a linear-communication protocol with threshold signatures rather than classic PBFT. Verify clients actually wait for $f+1$ matching replies; a client trusting one replica silently voids the whole construction.

### Sources

- [HotStuff paper (arXiv)](https://arxiv.org/abs/1803.05069)
- [Raft paper for the crash-fault contrast](https://raft.github.io/raft.pdf)## Cheat sheet

- Byzantine = arbitrary/malicious behaviour; crash = silence.
- n ≥ 3f+1, quorums 2f+1, intersection has honest majority.
- PBFT O(n²); HotStuff O(n) with threshold signatures.
- Use BFT across trust boundaries; crash tolerance plus security controls inside one.
