---
title: Coordination and consensus between agents (awareness level)
group: 17 · Latest AI systems design
order: 354
---
# Coordination and consensus between agents (awareness level)

> 17.2 Multi-agent systems design · Priority P2

## Definition

**Coordination and consensus between agents** covers how multiple agents agree on shared facts or decisions when no single agent is in charge: who leads, what the current state is, whether a proposal is accepted. Classical distributed consensus (Paxos, Raft) lets machines agree on a value despite crashes; agent systems occasionally need analogous guarantees — one agent must own a task, a group must commit to one plan, a claim must be accepted or rejected once. This is an awareness-level topic: the skill is recognising when you need agreement machinery, and usually concluding that a coordinator, a database transaction, or a voting heuristic is the right-sized answer.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agents propose     |     | coordination /     |     | agreed action      |
|                    | --> | vote               | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- timeout / fallback ----+
```

## Intuition

Agents feel like they should "discuss and agree", but LLM discussion is not consensus: it has no termination guarantee, no fault model, and participants can be persuaded by fluent nonsense. Real consensus protocols exist because agreement under failure is genuinely hard — the FLP result says deterministic consensus is impossible in a fully asynchronous system with even one crash fault, which is why Raft/Paxos rely on timeouts and leader election. The practical insight: borrow consensus from infrastructure (a database, etcd, a queue) for the few facts that must be agreed exactly, and use lightweight voting or a designated decider for judgement calls.

## How it works

Classify the agreement needed. **(1) Exclusive ownership** — exactly one agent works on a task, sends an email, or edits a file. Solution: atomic claim via database compare-and-swap or a lease with expiry (lock with TTL, renewed by heartbeat); fencing tokens prevent a zombie owner from acting after losing the lease. **(2) Single committed decision** — the group must pick one plan and all proceed on it. Solution: a coordinator decides, or agents vote and the result is written once to shared state with a version; others read the committed version, not each other's opinions. **(3) Judgement aggregation** — which answer is best. Solution: independent proposals, then majority vote, ranked choice, or a judge model; this is statistics, not consensus, and needs no fault tolerance. **(4) Shared evolving state** — a plan or document many agents edit. Solution: versioned state with optimistic concurrency, or CRDTs if edits must merge without coordination.

```
claim task: UPDATE tasks SET owner=?, lease_until=now+60s WHERE id=? AND (owner IS NULL OR lease_until<now)
fencing: every write carries lease epoch; store rejects writes with stale epoch
quorum intuition: majority of 2f+1 nodes tolerates f failures (Raft/Paxos)
```

Where genuine consensus infrastructure appears: leader election for a coordinator (etcd/ZooKeeper leases), exactly-once task claiming (database), ordered event logs (Kafka partitions), and configuration/state stores (Raft-backed). Note the pattern — consensus is delegated to systems built for it, with agents as clients. Byzantine fault tolerance (agents actively lying) is almost never the right frame inside one organisation; prompt injection can make an agent behave adversarially, but the defence is permissions and verification, not BFT protocols with their 3f+1 overhead.

## Worked example

Hypothetical: a fleet of 20 support agents pulls tickets from a shared queue; two agents answering the same customer is a visible failure. No agent-to-agent protocol is needed: claiming a ticket is one atomic update with a 5-minute lease; the agent heartbeats to extend while working; if it crashes, the lease expires and another agent claims the ticket. A fencing epoch increments per claim, and the send-reply operation checks the epoch, so a crashed-then-recovered agent cannot send a duplicate reply after losing ownership. Contrast a design-review panel of 5 agents voting on an architecture: majority vote with a judge tiebreak is fine, because a wrong-but-agreed answer is a quality issue, not a consistency violation. Same word "agreement", completely different machinery — that distinction is the interview answer.

## Comparisons & trade-offs

| Need | Mechanism | Guarantee | Cost/complexity |
|---|---|---|---|
| Exclusive ownership | DB claim + lease + fencing | At most one owner | Low; needs careful expiry |
| Committed decision | Coordinator or single versioned write | One value, all readers see it | Coordinator availability |
| Judgement aggregation | Vote / judge model | Statistical, no fault tolerance | Extra model calls |
| Mergeable shared state | CRDTs, optimistic versioning | Convergence without coordination | Schema constraints |
| True consensus | Raft/Paxos via etcd etc. | Agreement despite crashes | Operational weight; delegate, don't build |
| LLM discussion to agreement | Debate rounds | None formal | Persuasion, non-termination |

## Failure modes & traps

- **Discussion mistaken for consensus:** agents "agreeing" in chat gives no guarantee all will act on the same value, or that discussion terminates.
- **Lease without fencing:** an expired owner wakes up and writes anyway; epochs must be checked on every write.
- **Consensus overkill:** running Raft among agents when a database row would do; agreement machinery is operational debt.
- **Vote among correlated agents:** same model, same prompt, same error — majority amplifies shared bias; diversify inputs or models.
- **Coordinator as unexamined single point of failure:** if the decider dies, who decides? Lease-based leader election for the coordinator itself.
- **Clock-based reasoning:** lease expiry across machines suffers clock skew; use the store's clock, generous TTLs, and fencing.

## Interview follow-ups

**Q: Do agents need Paxos/Raft between themselves?** A: Almost never directly. Delegate agreement to infrastructure — database claims, etcd leases, ordered logs — and keep agents as clients of those guarantees.

**Q: How do you ensure exactly one agent handles a task?** A: Atomic claim with lease and heartbeat, fencing epoch checked on writes, expiry-based recovery after crashes.

**Q: Voting versus consensus?** A: Voting aggregates judgement with no fault model; consensus guarantees one committed value despite failures. Different problems, different tools.

**Q: What if the coordinator dies?** A: Leader election via lease in a consensus-backed store; the new coordinator reads committed state and continues.

**Q: When are CRDTs the answer?** A: Shared state edited concurrently by agents that must merge without coordination — collaborative documents, annotations — accepting eventual consistency.

## Deep dive — derivations, edge cases and decision rules

### Quorums, leases, and what voting really guarantees

Consensus safety rests on quorum intersection: with $n = 2f+1$ replicas, any two majorities overlap in at least one node, so two conflicting decisions cannot both gather a majority without that node voting twice, which the protocol forbids. Availability needs $f+1$ live nodes, hence 3 nodes tolerate 1 failure and 5 tolerate 2, while write latency is set by the $(f+1)$-th fastest response. Leases trade safety margin for recovery speed: a lease of length $T$ with heartbeat interval $h$ detects a dead owner within about $T$, but a live owner whose heartbeats are delayed beyond $T$ — garbage-collection pause, network partition — loses ownership while still acting. Fencing epochs are what make that survivable, because downstream stores reject writes carrying stale epochs.

Voting among agents is statistics with a correlation caveat. Condorcet's jury theorem says majority accuracy rises with $n$ when voters are independent and each better than chance. With pairwise error correlation $\rho$, effective voters are near

$$n_{\text{eff}} \approx \frac{n}{1+(n-1)\rho}$$

so correlation, not headcount, is the binding term; nine agents at $\rho = 0.5$ count as about 1.8 independent votes. The practical lever is decorrelating inputs — different evidence subsets, tools, or model families — not adding lookalike voters.

### Second example: warehouse robots claiming picking tasks

Hypothetical: 60 software agents coordinate warehouse robots, claiming picking tasks from a shared store. Each claim is a compare-and-swap with a 30-second lease, heartbeated every 10 seconds, and a fencing epoch checked by the robot gateway before motion commands. Task completion averages 4 minutes, so a healthy claim heartbeats about 24 times. If an agent crashes, its task becomes claimable within 30 seconds; with 2,000 tasks a day and a 0.5% agent-crash rate per task, about 10 tasks a day wait an extra half minute — acceptable. Duplicate picks require both a lease expiry during a pause and a gateway that ignores epochs; with fencing enforced, the stale owner's motion command is rejected and logged.

Sensitivity: shorten the lease to 6 seconds with 2-second heartbeats and crash recovery drops to 6 seconds, but ordinary network jitter of a few seconds now causes false expiries: if 1% of heartbeats are delayed beyond 6 seconds, roughly a fifth of 4-minute tasks experience at least one false takeover attempt, each generating fencing rejections and replanning churn. Lengthen the lease to 5 minutes instead and false takeovers vanish, but crashed agents strand tasks for 5 minutes, which at peak volume misses dispatch cut-offs. The optimum sits where heartbeat-delay tail and recovery deadline cross, and it is measurable from heartbeat latency histograms.

### Edge cases agreement machinery must handle

- **Split-brain coordinators:** a partitioned coordinator keeps issuing decisions while a new one is elected; decisions must carry epochs that executors verify.
- **Clock skew on lease expiry:** comparing timestamps across machines invites early expiry; let the store's clock govern, or use monotonic revisions.
- **Vote ties and abstentions:** even-sized panels and agents abstaining on low confidence need a defined tiebreak before the vote, not improvisation after.
- **Committed but unread decision:** the group commits a plan to shared state, but an agent acting on a cached copy executes the old plan; version checks precede action.
- **Byzantine-flavoured injection:** a compromised agent votes maliciously; inside one organisation the fix is permissioning and input sanitisation, not $3f+1$ protocols.

### Decision rules

- If exactly one actor may perform an action, then use an atomic claim with lease and fencing; never rely on agents agreeing in conversation.
- If heartbeat p99 delay exceeds one third of lease length, then lengthen the lease or fix the heartbeat path before tuning anything else.
- If voter correlation is plausibly above 0.4, then invest in diverse evidence before enlarging the panel.
- If a decision must survive coordinator death, then write it once to a consensus-backed store and have executors read that version.
- If agreement is only about quality of judgement, then vote or use a judge and skip consensus infrastructure entirely.

### Sources

- [Ongaro and Ousterhout — In Search of an Understandable Consensus Algorithm (Raft paper)](https://raft.github.io/raft.pdf)
- [etcd documentation — API guarantees](https://etcd.io/docs/v3.5/learning/api_guarantees/)

## Cheat sheet

- Classify agreement: ownership, committed decision, judgement, mergeable state.
- Ownership = atomic claim + lease + fencing epoch.
- Judgement = vote/judge; consensus = infrastructure (DB, etcd, log), not LLM chat.
- Quorum: 2f+1 nodes tolerate f crash failures.
- FLP: no deterministic async consensus with faults — timeouts and leaders exist for a reason.
- BFT is rarely the frame internally; permissions and verification are.
