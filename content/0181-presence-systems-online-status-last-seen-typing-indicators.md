---
title: Presence systems: online status, last-seen, typing indicators
group: 9 · Real-time & geo
order: 181
---
# Presence systems: online status, last-seen, typing indicators

## Definition
A presence system tracks whether users are online, away, or offline, when they were last seen, and ephemeral signals like typing indicators, and distributes those updates to interested parties (friends, chat participants) in near real time. Presence is soft state: derived from connection heartbeats, tolerant of brief inaccuracy, and expensive if implemented naively because every status change fans out to every watcher.

## Intuition
Presence feels trivial — a green dot — until scale arrives: a user with 1,000 friends toggling online creates 1,000 updates, and mobile networks flap connections constantly, generating storms of online/offline churn that mean nothing. Good presence design dampens flapping, batches updates, and accepts that "online" really means "a device was connected recently".

## Diagram

```
[Device heartbeat] --> [Presence service: TTL state] --> [Watchers]
[Typing event] ------> [Ephemeral pub/sub, 3-5s TTL] --> [Chat members]
```

## How it works / Formal theory
Clients hold a WebSocket/long-poll connection to a gateway; gateways write presence to a fast store (Redis) keyed by user with a TTL refreshed by heartbeats:

```
SET presence:user123 {status: online, device: phone, ts} EX 60
heartbeat every 20-30s refreshes TTL; expiry => offline, last_seen = expiry - TTL
```

Multi-device: presence aggregates per-device states (online if any device active; typing scoped to a conversation and device). Distribution: watchers subscribe to presence of their contacts/chat members; updates publish via pub/sub to gateways holding watchers. Fan-out cost is the core constraint: total updates = status changes × watchers per user. Mitigations: only distribute to users currently viewing relevant screens (subscribe on demand), coalesce rapid toggles (debounce offline by 10–30 seconds to absorb reconnects), batch updates per watcher, and cap watcher lists. Typing indicators are pure ephemeral pub/sub with short TTL (3–5 seconds, refreshed while typing, never persisted). Last-seen is persisted on disconnect/expiry, with privacy controls (hide last-seen, show only to contacts) enforced at read/distribution time. Approximate presence for huge audiences (a celebrity's followers) is sampled or omitted entirely.

## Worked example
Hypothetical: 10 million concurrent users, average 150 friends, each user toggles status (including flaps) 20 times/day. Naive fan-out: 10M × 20 × 150 = 30 billion updates/day, about 350k/sec average and far higher at peak — most delivered to watchers who are not looking. With on-demand subscription (watchers subscribe only for chats/contacts on screen, averaging 8 active subscriptions per online user) and 20-second offline debounce cutting flap toggles by 70%, updates fall to roughly 10M × 6 × 8 = 480M/day (~5.6k/sec). Typing indicators: 1 million concurrent conversations, typing events throttled to one per 3 seconds per typer, pub/sub only to conversation members — about 300k small messages/sec at peak, never touching a database.

Presence also interacts with battery and data usage: aggressive heartbeats keep radios awake on mobile devices. Platforms therefore piggyback presence on the existing push/long-lived connection where possible, lengthen heartbeat intervals when the app is backgrounded, and accept coarser presence (active in last 15 minutes) for background states. The product decision is how precise the green dot must be; engineering cost rises steeply as precision approaches real time for every contact. Aggregating presence at the gateway — one heartbeat refreshing user, device, and conversation subscriptions together — avoids multiplying traffic per feature.

Sharding presence by user ID spreads heartbeat writes, but watcher subscriptions concentrate on popular users; caching hot presence values at gateways for a few seconds absorbs read spikes when many watchers open the same profile. Presence reads should also degrade gracefully: if the presence store is unavailable, showing no dot is better than failing the chat screen.

## Comparisons & trade-offs

| Mechanism | Freshness | Cost | Notes |
|---|---|---|---|
| Heartbeat + TTL in Redis | TTL granularity | Writes per heartbeat | Simple, robust to crashes |
| Connection registry as presence | Immediate on connect/disconnect | Registry churn | Flapping without debounce |
| Polling presence API | Poll interval | Request load | For low-scale or fallback |
| On-demand subscription | Immediate for viewers | Low fan-out | Subscription management |
| Broadcast to all friends | Immediate | Huge fan-out | Only small scale |

## Failure modes & traps
- Flapping: mobile reconnects spamming online/offline to all watchers; debounce and coalesce.
- Presence store as a single hot Redis; shard by user and keep values tiny.
- Typing indicators persisted or sent through durable queues; they are ephemeral by definition.
- Privacy leaks: last-seen/online visible to blocked users or non-contacts despite settings.
- Multi-device conflicts: phone offline, desktop online, status flickers; aggregate per user.
- Clock-based last-seen from client timestamps instead of server receipt time.

## Interview follow-ups
**Q1: How do you detect offline when a client crashes without disconnecting?** Heartbeat TTL expiry in the presence store; last-seen derived from last heartbeat.
**Q2: A celebrity with 50M followers comes online. Fan-out?** Do not broadcast; presence for high-follower accounts is pull-based or omitted, and watchers fetch on view.
**Q3: Typing indicator design?** Ephemeral pub/sub to conversation members, client throttles to one event per few seconds, receivers expire after ~5 seconds, nothing persisted.
**Q4: Presence accuracy vs cost trade-off?** Debounce offline, subscribe on demand, batch; accept seconds of staleness for orders-of-magnitude less fan-out.

## Deep dive — derivations, edge cases and decision rules

Presence cost is governed less by how many users exist than by the product of change rate and audience, so model the two separately. Let $N$ be concurrently connected users, $\lambda$ the mean status transitions per user per second after debouncing, and $\bar{w}$ the mean number of *active* watchers who actually receive each transition. Delivered updates per second are then $U = N\lambda\bar{w}$, while heartbeat write load is $H = N/h$ for heartbeat interval $h$, independent of watchers. The asymmetry matters: heartbeats scale with connections, fan-out scales with the social graph. If transitions arrive as a Poisson process and offline is declared after a debounce window $d$, a reconnect gap shorter than $d$ produces no visible transition at all, so the effective $\lambda$ is the raw flap rate multiplied by the probability a gap exceeds $d$:

$$U = N \lambda_{\text{raw}} \, P(\text{gap} > d) \, \bar{w}, \qquad H = \frac{N}{h}$$

Choosing $h$ also sets worst-case detection latency: with TTL $T = kh$ for integer $k \geq 2$, a crashed client is declared offline between $(k-1)h$ and $kh$ after its last heartbeat, so freshness is bought directly with write load and radio wake-ups. Typing indicators obey a different budget: with $C$ conversations, $t$ typers each, and throttle interval $s$, rate is $Ct/s$ and gateway egress, not storage, binds.

**Second hypothetical example.** Suppose a workplace chat product has 2.4 million concurrent users, each generating 9 visible transitions per day after a 15-second debounce, with a mean of 22 active watchers because team channels keep many rosters open. Daily fan-out is $2.4\text{M} \times 9 \times 22 \approx 475$ million updates, about 5,500 per second on average and perhaps 16,000 per second in the morning peak. Heartbeats every 45 seconds add $2.4\text{M}/45 \approx 53{,}000$ writes per second to the presence store — nearly ten times the fan-out rate, which reverses the usual intuition and argues for aggregating heartbeats at the gateway, refreshing many users' TTLs in pipelined batches. Sensitivity check: if the debounce window halves to about 7 seconds and flap-driven transitions double to 18 per day, fan-out doubles to roughly 950 million updates daily while heartbeat load is unchanged; if instead the heartbeat interval doubles to 90 seconds, store writes halve to about 27,000 per second but worst-case offline detection stretches from roughly two minutes to four, which users notice as colleagues appearing online after leaving.

Edge cases beyond simple flapping deserve explicit handling. A user whose phone is online but whose app is backgrounded and throttled by the OS may miss heartbeats while still receiving pushes, so "offline" would be wrong in a way that matters for delivery decisions; a distinct "reachable by push" state avoids conflating the two. Clock disagreement between gateways can make last-seen move backwards when a user reconnects through a gateway whose clock lags; stamp transitions with a monotonic per-user version and let watchers discard older versions. Finally, presence itself is a side channel: an attacker who can watch a victim's dot can infer sleep and work patterns even if message content is encrypted, so watcher eligibility is a privacy control, not merely a load control.

Decision rules follow from the equations. If $\bar{w}$ is large because rosters stay open, then invest in subscription scoping and update coalescing before adding store capacity, because fan-out, not heartbeats, will dominate egress. If heartbeat writes exceed fan-out, as in the example above, then lengthen $h$ or batch TTL refreshes at gateways, because detection latency degrades linearly while write load falls proportionally. If a surface only needs "active recently", then publish coarse buckets (now, last hour, today) rather than exact transitions, because bucketing collapses $\lambda$ almost to zero. If an account's watcher count exceeds a threshold where one transition costs more than a profile fetch, then switch that account to pull-based presence, because broadcast cost grows with audience while pull cost grows only with actual views.

### Sources
- [RFC 6121: Extensible Messaging and Presence Protocol — Instant Messaging and Presence](https://www.rfc-editor.org/rfc/rfc6121.html)
- [Redis Pub/Sub documentation](https://redis.io/docs/latest/develop/interact/pubsub/)

## Cheat sheet
- Presence = heartbeat + TTL soft state; expiry means offline.
- Fan-out = changes × watchers; subscribe on demand and debounce flaps.
- Typing: ephemeral pub/sub, 3–5s TTL, never stored.
- Aggregate multi-device state per user.
- Enforce privacy (last-seen visibility) at distribution time.
- High-follower accounts: pull-based presence, never broadcast.
