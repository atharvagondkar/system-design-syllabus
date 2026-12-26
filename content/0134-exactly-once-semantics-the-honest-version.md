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

## Cheat sheet

- Timeout ambiguity (lost message vs lost ack) makes pure exactly-once delivery impossible.
- Effectively-once = at-least-once + idempotent processing.
- Kafka/Flink EOS is scoped; external side effects need idempotency keys.
- Dedupe retention must exceed maximum redelivery delay.
