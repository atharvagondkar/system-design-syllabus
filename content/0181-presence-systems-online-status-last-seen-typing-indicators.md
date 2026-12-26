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

## Cheat sheet
- Presence = heartbeat + TTL soft state; expiry means offline.
- Fan-out = changes × watchers; subscribe on demand and debounce flaps.
- Typing: ephemeral pub/sub, 3–5s TTL, never stored.
- Aggregate multi-device state per user.
- Enforce privacy (last-seen visibility) at distribution time.
- High-follower accounts: pull-based presence, never broadcast.
