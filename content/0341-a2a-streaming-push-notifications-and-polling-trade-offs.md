---
title: A2A streaming, push notifications and polling trade-offs
group: 17 · Latest AI systems design
order: 341
---
# A2A streaming, push notifications and polling trade-offs

## Definition
A2A clients track long-running tasks three ways: streaming (Server-Sent Events delivering status and artefact updates as they happen), push notifications (server webhooks to a client-registered callback on state changes), and polling (client periodically fetches task state). The trade-off is latency and freshness versus connection management, reachability, and operational complexity, chosen per task duration and client topology — interactive UI, backend service, or batch automation.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| client agent       |     | stream (SSE) /     |     | remote agent task  |
|                    | --> | push webhook       | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- poll = reconciliation ----+
```

## Intuition
Streaming is watching the kitchen pass: immediate, but you must stay at the counter. Push is a text when your table is ready: efficient, but the restaurant needs your number and you must trust the text. Polling is walking up to ask every few minutes: simple and robust, wasteful and slow to notice. Real systems mix them: stream while the user watches, push for background completion, poll as the reconciliation backstop.

## How it works / Formal theory
Streaming: client opens SSE stream on message send or task subscription; server emits events — status updates, artefact chunks (append semantics), final state — with event IDs for resumability after disconnect. Requirements: heartbeat comments to survive proxies, disable response buffering, backpressure policy for slow consumers, and reconnect with last-event-ID to avoid missing transitions. Streaming suits interactive clients and incremental artefacts (draft text, partial results).

Push notifications: client registers a webhook URL and auth (bearer token, signed payloads) per task/context; server POSTs state-change notifications with retry/backoff on failure. Requirements: client must be publicly reachable (problematic for laptops/mobile — hence push via platform services or relay), verify signatures to prevent spoofed completions, deduplicate notifications (at-least-once delivery), and handle ordering (notifications may arrive out of order; include state timestamp/sequence and fetch task on doubt).

Polling: GET task at intervals with exponential backoff and jitter; simple, firewall-friendly, works everywhere; cost is request volume and detection latency (average half the poll interval). Polling with conditional requests/ETags reduces payload. Numbers: 100k concurrent tasks polled every 10 s = 10k QPS of mostly no-change responses; every 60 s = 1.7k QPS with up to a minute's completion delay. Hybrid design: stream/push for timeliness, slow poll (minutes) as reconciliation to catch missed events, because every push/stream system eventually drops something.

```
streaming: SSE events, resumable IDs, heartbeats; best latency, connection cost
push:      webhook POST, signed, retried, dedupe; needs reachable client
polling:   GET task, backoff+jitter, ETag; simple, detection lag = interval/2 avg
hybrid:    push/stream primary + slow poll reconciliation
```

Security across modes: task access authorised per identity; webhook URLs validated against SSRF (no internal addresses); notification payloads minimal (task ID + state), details fetched over authenticated channel.

## Worked example
Hypothetical: a research-agent platform runs 20k concurrent tasks averaging 15 minutes. Interactive web clients stream status and partial artefacts over SSE with resumable event IDs; disconnects reconnect and replay missed events. Backend integrators register signed webhooks; the platform retries failed deliveries for 24 h with backoff and includes sequence numbers. A reconciliation poller checks tasks with no update in 10 minutes, catching the small fraction of lost notifications. Polling-only clients are rate-limited to 30 s intervals with ETag support. Result: median completion-notice latency under 2 s for streaming/push clients, bounded polling load, and no task silently lost.

Choosing modes per task rather than per integration is the mature pattern: short tasks poll once or stream, long interactive tasks stream then fall back to push when the client disconnects, and batch delegations rely on webhooks with reconciliation. Cost accounting should include connection holding, webhook retry infrastructure, and polling load at peak concurrency, not just happy-path latency. Clients also need deadline policy: if no terminal state arrives by a budget, cancel, escalate, or proceed with partial artefacts according to the task's value. Testing must cover disconnect/reconnect, duplicate and out-of-order notifications, and webhook endpoint downtime, because those paths run rarely and fail silently.

## Comparisons & trade-offs
| Mode | Notice latency | Client requirement | Server cost | Failure handling |
|---|---|---|---|---|
| Streaming SSE | immediate | hold connection, reconnect logic | connections, fan-out | resume by event ID |
| Push webhook | seconds | public endpoint, signature verify | retry queues | at-least-once, dedupe, reorder |
| Polling | interval/2 average | none special | request volume | inherently self-healing |
| Hybrid push + slow poll | seconds, with backstop | webhook + timer | moderate | reconciliation catches loss |

## Failure modes & traps
SSE through buffering proxies appearing frozen; missing heartbeats killed by idle timeouts. Webhook spoofing without signature verification triggering fake completions. Notification storms on mass state changes without rate limiting. Polling at fixed 1 s intervals from thousands of clients creating self-DDoS. Assuming push delivery is exactly-once or ordered. Streaming artefact chunks without append/identity semantics, corrupting incremental deliverables on reconnect.

## Interview follow-ups
**Q: Mobile client, long task?** A: Platform push (APNs/FCM) as wake-up plus poll/fetch on open; raw webhooks cannot reach the device.
**Q: Guarantee no missed completion?** A: Push/stream primary, slow reconciliation poll, terminal-state retention so late fetch still works.
**Q: Webhook security?** A: Signed payloads, timestamp tolerance, SSRF validation of callback URLs, minimal payload + authenticated fetch.
**Q: Polling interval choice?** A: From task duration distribution and load budget; backoff as task ages, jitter always.
**Q: Streaming reconnect duplicates?** A: Event IDs and artefact chunk identity; client applies idempotently.

## Deep dive — derivations, edge cases and decision rules

### Optimising the poll interval instead of guessing it

Polling trades server load against detection lag, and the trade has an optimum once both sides carry prices. For $N$ concurrent tasks polled every $\Delta$ seconds, request load is $N/\Delta$ and mean lag is $\Delta/2$. If each poll costs $c_p$ in infrastructure and each second of completion lag costs $c_\ell$ in user or downstream value, total cost rate is

$$
C(\Delta)=\frac{N c_p}{\Delta}+\frac{N c_\ell \Delta}{2},\qquad \Delta^{*}=\sqrt{\frac{2 c_p}{c_\ell}}
$$

under the simplifying assumption that lag cost accrues per task. The striking feature is that $\Delta^{*}$ does not depend on $N$: scale changes total cost, not the optimal interval, until rate limits or connection limits bind. Streaming replaces poll load with held connections and event fan-out, cost roughly proportional to concurrent streams and event rate, while push replaces both with webhook delivery infrastructure, retries, and the obligation to verify signatures and deduplicate at-least-once notifications. Hybrids exist because each mechanism fails differently: streams break on disconnects, webhooks fail when receivers are down, and polling, for all its waste, is self-healing, which is why a slow reconciliation poll remains the backstop even in push-first designs.

### Fleet-maintenance agents, three ways to listen

Imagine a hypothetical logistics platform delegating vehicle-diagnostics tasks to specialist agents, with 60,000 tasks active at peak and median duration 40 minutes. Polling every 60 seconds means 1,000 requests per second, mostly reporting no change, with mean completion lag of 30 seconds. Polling every 10 seconds cuts lag to about 5 seconds but raises load to 6,000 requests per second; with ETags most responses are tiny, yet authentication, routing and logging still cost real CPU. Sensitivity to task duration matters more than to count: if a software update makes median duration 4 minutes instead of 40, a 60-second interval means lag is a large fraction of task life and clients perceive the system as broken, arguing for streaming or push for that task class. Conversely, overnight batch diagnostics with no waiting human can poll every 10 minutes, dropping load to 100 requests per second, because lag cost $c_\ell$ is near zero. The same platform should therefore run different notification strategies per task class, chosen from duration and lag value, not one global setting.

### Failure physics of each channel

SSE streams die silently through buffering proxies and idle timeouts; heartbeats, disabled buffering, and resumable event IDs are the countermeasures, and clients must apply artefact chunks idempotently after reconnect. Webhooks arrive duplicated and out of order, so sequence numbers or state timestamps plus a confirming fetch prevent a stale working notification from overwriting a completed state. Webhook endpoints are an SSRF surface: validate callback URLs, block internal addresses, sign payloads, and keep payloads minimal with details fetched over an authenticated channel. Polling clients that synchronise, for example after a mass reconnect, create thundering herds unless jitter spreads them. Push registration itself can leak: a webhook URL containing a secret token will end up in logs unless handled as a credential. Terminal-state retention bounds all of this, because a client that missed every notification must still be able to fetch the outcome hours later.

### Channel selection rules

- If a human watches progress interactively, then stream; if a backend system reacts to completion, then use signed push with deduplication.
- If median task duration is under about five poll intervals, then polling alone will feel broken, so shorten the interval or change channel.
- If clients cannot receive inbound connections, then do not design around raw webhooks; use platform push as a wake-up plus fetch.
- If notifications drive money or safety actions, then confirm state with an authenticated fetch before acting on any single notification.
- If you adopt push or streaming, then keep a slow reconciliation poll, because missed events are a when, not an if.

### Sources
- [Agent2Agent protocol specification](https://a2a-protocol.org/dev/specification/)
- [Server-Sent Events, HTML standard](https://html.spec.whatwg.org/multipage/server-sent-events.html)

## Cheat sheet
- Stream for interactive, push for backend, poll as universal backstop.
- SSE: heartbeats, no proxy buffering, resumable event IDs.
- Webhooks: signed, retried, deduped, sequence-checked; SSRF-validate URLs.
- Poll load = tasks/interval; backoff + jitter + ETags.
- Hybrid wins: timely notice plus reconciliation, terminal states retained.

## Primary sources


- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/
