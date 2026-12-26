---
title: Webhooks: delivery, retries, signing, ordering
group: 7 · Async & streaming
order: 148
---
# Webhooks: delivery, retries, signing, ordering

> 7.1 Queues & pub-sub · Priority P1

## Definition

Webhooks are HTTP callbacks: a provider POSTs event notifications to a consumer-registered URL when something happens (payment succeeded, order shipped). A production webhook system provides at-least-once delivery with retries and backoff, payload signing for authenticity, event IDs for idempotent handling, and ordering guarantees that are usually weak (per-resource at best). Consumers must acknowledge quickly (2xx), process asynchronously, verify signatures, and tolerate duplicates and out-of-order delivery.

## Intuition

Webhooks invert polling: instead of consumers asking "anything new?" every minute, providers push events as they occur. The catch is that the provider now depends on consumer availability and correctness: endpoints go down, respond slowly, or reject payloads. Delivery infrastructure — queues, retry schedules, signing secrets, replay tooling — is what separates a webhook feature from a webhook liability. Stripe, GitHub and Shopify webhook designs are the reference implementations.

## Diagram

```text
Event --> Webhook sender --POST + HMAC signature--> Receiver endpoint
             | 2xx: done    | timeout/5xx: retry w/ backoff + jitter
             v              v
        delivery log     DLQ / disable endpoint after repeated failure
Receiver: verify signature, dedupe by event id, ack fast, process async.
```

## How it works / Formal theory

Provider side: event generated → persisted in delivery queue → POST with headers (event ID, timestamp, signature) → 2xx marks delivered; failure retries with exponential backoff over hours/days (Stripe retries up to 3 days), then marks failed and may disable the endpoint after sustained failure. Signing: HMAC-SHA256 over `timestamp.payload` with a per-endpoint secret; consumer recomputes and compares in constant time, rejecting stale timestamps to prevent replay.

```
Signature: HMAC_SHA256(secret, timestamp + "." + raw_body)
Consumer checks: signature valid, |now - timestamp| < 5 min, event_id not seen before
Delivery: at-least-once; duplicates expected; ordering not guaranteed globally
Consumer ack: return 2xx fast (< few seconds), enqueue for async processing
Retry schedule example: immediate, 5 min, 30 min, 2 h, 6 h, ... up to days
```

Ordering: providers may sequence per resource or include version/sequence numbers; consumers reconcile by fetching current state from the API when events arrive out of order ("thin" webhooks carrying only IDs force this pattern).

## Worked example (hypothetical)

Hypothetical: a payments provider sends 1M webhooks/day to 20,000 merchant endpoints. 2% of endpoints are down at any time, so ~20,000 deliveries enter retry queues daily; backoff spreads retries to avoid hammering recovering endpoints. A merchant endpoint that takes 30 seconds to respond ties up delivery workers; provider timeout at 10 seconds plus per-endpoint concurrency limits isolate slow consumers. A merchant reports a missing payment event: support replays from the delivery log by event ID — possible only because deliveries are persisted with payloads and attempt history. Duplicate delivery after a merchant timeout (they processed but responded late) is absorbed by merchant-side idempotency on event ID, which provider documentation mandates and sandbox tooling tests.

## Comparisons & trade-offs

| Aspect | Webhooks | Polling API | Streaming (WebSocket/Kafka) |
| --- | --- | --- | --- |
| Latency | Seconds | Poll interval | Sub-second |
| Consumer requirement | Public HTTPS endpoint | Any client | Persistent connection |
| Delivery guarantee | At-least-once with retries | Consumer-controlled | Offset-based replay |
| Ordering | Weak/per-resource | Query-defined | Per partition |
| Operational burden | Provider retry infra; consumer idempotency | Consumer load on API | Connection management |
| Fits | B2B event notification | Simple integrations, reconciliation | Real-time internal/first-party |

## Failure modes & traps

- Consumer processing synchronously before acking, causing provider timeouts and duplicate deliveries.
- No signature verification, accepting forged events from anyone who finds the URL.
- Assuming exactly-once or ordered delivery; duplicates and reordering are normal.
- Provider retrying aggressively without backoff, DDoSing a recovering consumer.
- No delivery log/replay tooling, making missing-event reports undebuggable.

## Interview follow-ups

**Q: Secure a webhook endpoint.** A: HMAC signature verification with timestamp tolerance, HTTPS, constant-time comparison, secret rotation support.

**Q: Handle out-of-order events.** A: Version/sequence checks per resource, or fetch current state from API on receipt (thin payloads).

**Q: Consumer down for a day — design?** A: Persisted delivery queue, backoff retries over days, endpoint disablement policy, replay API for recovery.

**Q: Why ack fast and process async?** A: Provider timeouts trigger retries and duplicates; quick 2xx plus internal queue decouples processing latency.

**Q: Webhooks vs polling for reconciliation?** A: Webhooks for timeliness, periodic polling/reconciliation as the safety net for missed events.

Provider-side maturity shows in the developer experience around failure: endpoint health dashboards, delivery attempt logs with response codes, manual replay, secret rotation without downtime, and sandbox events for testing consumer handling of duplicates and signature failures. Consumer-side maturity shows in reconciliation: a periodic job comparing provider state (via API) with local state catches whatever webhooks missed, converting webhook loss from a correctness risk into a latency risk. Designs that treat webhooks as the sole source of truth, with no reconciliation path, eventually diverge silently.

Secret rotation deserves a designed path: support two active secrets during rotation, sign with the new one, verify against either, then retire the old. Forcing flag-day secret changes across thousands of consumer endpoints guarantees breakage and support load.

Webhook versioning should follow API versioning discipline: additive payload changes by default, new event versions for breaking changes, and long overlap periods where both versions deliver. Consumers pin versions per endpoint so provider-side payload evolution never breaks integrations silently.

## Cheat sheet

- At-least-once, unordered, duplicates normal: consumers idempotent on event ID.
- HMAC signing with timestamp; verify before processing; ack fast, process async.
- Provider: persisted deliveries, exponential backoff retries, replay tooling.
- Thin payloads plus API fetch solve ordering/staleness.
