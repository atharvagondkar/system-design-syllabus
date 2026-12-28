---
title: Exactly-once semantics: the honest version
group: 6 · Distributed systems theory
order: 134
---
# Exactly-once semantics: the honest version

> 6.2 Consensus & coordination · Priority P0

## Definition

Exactly-once semantics would mean every message is delivered and its effects applied precisely one time despite crashes, retries and network failures. End-to-end exactly-once delivery over an unreliable network is impossible in the general case: a sender that times out cannot distinguish "message lost" from "acknowledgement lost", so it must retry (risking duplicates) or not (risking loss). The honest engineering version is **effectively-once processing**: at-least-once delivery combined with idempotent consumers or transactional state updates, so observable effects happen once even if messages arrive twice.

## Intuition

The impossibility is the Two Generals problem in work clothes. Any finite exchange of acknowledgements leaves one side unsure whether the last message arrived. Systems that advertise exactly-once have scoped the claim: Kafka's exactly-once covers produce-consume-transform within Kafka (idempotent producer plus transactions) provided downstream effects are also transactional or idempotent; the moment an effect escapes to an external system — an email sent, a card charged — the guarantee needs that system's cooperation via idempotency keys.

## Diagram

```text
Producer retry --> broker dedupe (producer id + sequence)
Consume-transform-produce: output + offset commit atomically (Kafka txn)
External side effect (charge card): idempotency key at the gateway
True exactly-once across systems: impossible. Effectively-once =
at-least-once delivery + idempotent processing.
```

## How it works / Formal theory

Building blocks: idempotent producers (producer ID + sequence number, broker dedupes retries); transactional writes (Kafka transactions atomically writing output records and consumer offsets); idempotent consumers (dedupe store/inbox keyed by message ID); idempotency keys on APIs (client-generated key, server stores result); deterministic processing with state checkpointing (Flink/Kafka Streams exactly-once state via barriers/transactions).

```
Delivery semantics:
  At-most-once:  send once, no retry        -> loss possible, no duplicates
  At-least-once: retry until ack            -> no loss, duplicates possible
  Effectively-once: at-least-once + idempotent processing -> effects once
Kafka EOS scope: idempotent producer + transactions across Kafka topics/offsets;
  external side effects still need idempotency keys at the target.
```

Flink achieves exactly-once state semantics with distributed snapshots (Chandy-Lamport barriers) plus transactional sinks; sinks that cannot transact fall back to at-least-once with idempotent writes (e.g. upserts keyed by deterministic IDs).

## Worked example (hypothetical)

Hypothetical: a payment consumer processing Kafka messages, 5,000/sec, charging cards via an external gateway. A consumer crashes after charging but before committing its offset; on restart it reprocesses the message and would charge twice. Fix: pass an idempotency key (the order ID) to the gateway, which returns the original result for repeats; record processed order IDs in the same database transaction as the ledger entry. Now redelivery is harmless: gateway dedupes, ledger insert conflicts and is skipped. Kafka transactions alone would not have helped, because the card charge is outside Kafka. Cost: dedupe storage for order IDs (retained, say, 30 days: 5,000 × 86,400 × 30 ≈ 13 billion rows is too many — so dedupe keys live in the orders table itself as a unique constraint, not a separate ever-growing log).

## Comparisons & trade-offs

| Claim | Actually guarantees | Boundary | Requirement |
| --- | --- | --- | --- |
| At-most-once | No duplicates | Everywhere | Accept loss |
| At-least-once | No loss | Everywhere | Handle duplicates |
| Kafka exactly-once | Atomic produce + offset commit | Within Kafka | Transactional producer/consumer |
| Flink exactly-once | State + transactional sinks | Supported sinks | Checkpointing, 2PC sinks |
| Effectively-once | Effects applied once | End-to-end with cooperation | Idempotency keys/dedupe at targets |

## Failure modes & traps

- Believing a broker feature removes the need for idempotent consumers with external side effects.
- Dedupe window shorter than the maximum redelivery delay, letting old duplicates through.
- Non-deterministic processing (timestamps, random IDs) making replays produce different effects that dedupe cannot match.
- Idempotency keys generated per attempt instead of per logical operation, defeating dedupe.
- Exactly-once configured but consumer isolation level left at read-uncommitted, exposing aborted transaction records.

## Interview follow-ups

**Q: Is exactly-once possible at all?** A: Delivery, no, in general. Effectively-once processing, yes, with at-least-once delivery plus idempotency/transactions at every effect boundary.

**Q: What does Kafka's exactly-once actually cover?** A: Idempotent producing and atomic consume-transform-produce across Kafka topics and offsets; external systems still need idempotency keys.

**Q: How do idempotency keys work on APIs?** A: Client sends a unique key per logical request; server stores key plus result and replays the result for retries within a retention window.

**Q: Flink exactly-once mechanism?** A: Barrier-based distributed snapshots for state, two-phase-commit sinks for outputs; non-transactional sinks need idempotent writes.

**Q: Design a dedupe store.** A: Unique constraint on message/operation ID in the same transaction as effects; prune beyond redelivery horizon; partition by key for scale.

Retention and key design decide whether idempotency works in practice. Keys must be stable per logical operation, scoped to the acting account or aggregate, and retained longer than any possible retry or redelivery — including manual replays weeks later, which argues for anchoring dedupe in durable business records (unique constraints on order IDs, payment references) rather than expiring caches. Response replay matters too: a duplicate request should return the original result, including generated IDs, not an error. Systems that dedupe effects but return inconsistent responses still confuse clients into retrying or double-acting downstream.

A useful review question for any pipeline claiming exactly-once is: where exactly does the guarantee end? Trace one message from producer to final side effect and mark each boundary — broker, consumer state, database, external API — checking which mechanism (idempotent producer, transaction, dedupe, idempotency key) covers it. Unmarked boundaries are where duplicates will eventually appear.

## Deep dive — derivations, edge cases and decision rules

The impossibility is an indistinguishability argument. A sender transmits a message and waits for an acknowledgement with timeout $\tau$. On timeout, two worlds are observationally identical: the message was lost, or the message arrived and the acknowledgement was lost. Any deterministic policy errs in one world — retry duplicates in the second, not retrying loses in the first. Adding more acknowledgement rounds only moves the uncertainty to the last message; this is the Two Generals result, and it caps delivery semantics at at-most-once or at-least-once over unreliable channels. Exactly-once *effects* escape the trap by changing what is counted: if processing is idempotent, the observable state after $m$ deliveries equals the state after one,

$$f(f(s)) = f(s) \quad \text{for every reachable state } s,$$

so duplicates become unobservable. Every real "exactly-once" feature is a scoped construction of this equation: Kafka's idempotent producer dedupes retries by producer ID and sequence number, Kafka transactions make output records and offset commits atomic within Kafka, and stream processors checkpoint state so replays recompute the same outputs. The guarantee ends exactly where the transaction boundary ends.

Duplicate volume is worth quantifying because it sizes dedupe. If each delivery independently fails after applying its effect but before acknowledgement with probability $q$, expected deliveries per message are $1/(1-q)$, and the duplicate rate is $q/(1-q)$. Dedupe retention must cover the maximum redelivery delay $D_{\max}$, so storage grows as $\lambda D_{\max}$ keys — the equation that forces dedupe into business tables at high $\lambda$.

**Second worked example (hypothetical).** An ad-click billing pipeline processes $60{,}000$ events/sec into hourly aggregates. Consumer crashes and rebalances cause $q = 0.002$ of events to be redelivered after their aggregate update but before offset commit: duplicates run at about $0.2\%$, or $120$ events/sec, inflating billed clicks by roughly $432{,}000$ per hour if unhandled — a revenue-integrity bug, not noise. Keeping a dedupe key per click for a $7$-day replay window needs $60{,}000 \times 604{,}800 \approx 3.6 \times 10^{10}$ keys, infeasible as rows. The workable design exploits determinism: aggregates are recomputed from immutable raw click logs keyed by click ID, so replay overwrites the same aggregate partition with identical values — idempotency by recomputation rather than by remembering every ID. Sensitivity: if $q$ rises to $2\%$ during a bad deploy, duplicate traffic hits $1{,}200$/sec and any non-idempotent sink (a downstream counter incremented per event) drifts $2\%$ within minutes, which is why sink design, not broker settings, decides correctness.

Ordering and exactly-once also interact: dedupe by message ID does not restore order, so a redelivered older update can overwrite a newer one unless version checks or per-key sequencing accompany dedupe. Systems claiming effectively-once state should specify whether the guarantee covers duplicates only, or duplicates plus reordering, because the mechanisms and the costs differ materially between the two claims.

Edge cases: non-deterministic processing — wall-clock timestamps, random sampling, "current exchange rate" lookups — makes replay produce different effects that no dedupe key can reconcile, so determinism or recorded decisions are prerequisites. Idempotency keys scoped too broadly (per user instead of per operation) suppress legitimate distinct operations; scoped too narrowly (per attempt) they dedupe nothing. Transactional producers with `read_uncommitted` consumers leak aborted records. Fencing matters when a zombie producer from before a failover keeps writing with an old epoch; broker-side producer fencing by transactional ID exists precisely for this.

Decision rules: state the boundary of every exactly-once claim in writing — which systems, which effects, what retention. Require dedupe retention $> D_{\max}$ including manual replay policy, and compute $\lambda D_{\max}$ before promising a dedupe table; above roughly $10^9$ keys, switch to deterministic recomputation or natural keys in business records. Treat any external side effect without an idempotency key at the target as at-least-once, whatever the broker marketing says, and test by killing consumers between effect and acknowledgement in staging.

### Sources

- [Apache Kafka documentation](https://kafka.apache.org/documentation/)
- [Apache Flink documentation](https://flink.apache.org/)## Cheat sheet

- Timeout ambiguity (lost message vs lost ack) makes pure exactly-once delivery impossible.
- Effectively-once = at-least-once + idempotent processing.
- Kafka/Flink EOS is scoped; external side effects need idempotency keys.
- Dedupe retention must exceed maximum redelivery delay.
