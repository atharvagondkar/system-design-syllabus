---
title: Push notifications: APNs/FCM, token management, collapse keys
group: 9 · Real-time & geo
order: 183
---
# Push notifications: APNs/FCM, token management, collapse keys

## Definition
Push notifications deliver messages to mobile devices via platform services: APNs for iOS, FCM for Android (and web). Apps register and receive a device token identifying that app installation; your server sends notifications referencing tokens to APNs/FCM, which deliver to devices, waking apps within platform limits. Token management (registration, refresh, invalidation), collapse keys (replacing pending notifications of the same type), priority, and TTL are the core design concerns.

## Intuition
You cannot hold connections to every phone: battery and platform policy forbid it. Apple and Google maintain one persistent connection per device shared by all apps, and you hand them messages to deliver. Your system's job is maintaining an accurate token registry, deciding what deserves a push versus silent sync, and respecting that delivery is best-effort — the notification is a nudge to fetch real data, not the data itself.

## Diagram

```
[App server] --> [APNs / FCM] --> [Device]
      ^  token registry: upsert on launch, delete on 410/UNREGISTERED
      +-- collapse key replaces pending notification of same type
```

## How it works / Formal theory
Registration: app obtains token from OS, sends it to your server with user/device metadata; tokens rotate (reinstall, restore, OS events) so every app launch re-registers and the server upserts. Sending: server → APNs HTTP/2 API (JWT or certificate auth, topic = bundle ID) or FCM HTTP v1 API (OAuth, project-scoped), with payload: alert (title/body), badge, sound, custom data, priority (APNs 10 immediate / 5 power-conserving; FCM high/normal), expiration/TTL, and collapse ID (APNs `apns-collapse-id`, FCM `collapse_key`, max 4 distinct collapse keys pending per device on FCM). If the device is offline, the platform stores a limited queue (APNs keeps the latest per collapse ID / one notification per app in some cases; FCM stores up to 100 messages) until TTL expiry. Feedback: APNs returns 410 Unregistered, FCM returns `UNREGISTERED`/`INVALID_ARGUMENT` — delete those tokens immediately or waste quota and risk throttling. Silent/background pushes (content-available) wake the app briefly for sync but are aggressively throttled by iOS based on usage.

```
delivery = best-effort; design payloads as pointers: {type, id} -> app fetches state
token hygiene: upsert on launch, delete on 410/UNREGISTERED, expire stale tokens
rate: APNs/FCM quotas per project/topic; batch, retry 5xx with backoff, never retry 4xx blindly
```

## Worked example
Hypothetical: a messaging app with 20 million registered tokens, 8 million daily active devices, sending 60 million pushes/day. Token table holds (user_id, device_id, token, platform, app_version, last_seen); daily, APNs/FCM responses mark ~0.5% of targeted tokens invalid (300k) which are deleted, keeping the registry clean. A group chat with 200 messages while a user is offline uses collapse key = conversation_id, so the device receives one notification ("200 messages") instead of 200 buzzes; the app syncs actual messages on open. Breaking-news pushes to 8M devices are fanned out over 10 minutes (13k/sec) to respect provider throughput and avoid thundering-herd app opens hitting the API simultaneously; payloads carry only an article ID.

Notification preferences and quiet hours belong server-side, evaluated at send time per user timezone and category, because devices may be offline when preferences change. A preference check adds a lookup to the fan-out path; caching preferences with short TTLs keeps it cheap while honouring opt-outs promptly — sending against an opt-out is both a trust and a platform-policy problem.

Delivery analytics close the loop: track sent, provider-accepted, and app-opened rates per campaign and platform. A sudden drop in acceptance usually signals token rot or a certificate/key problem; a drop in opens signals content or fatigue. Without this instrumentation, push failures are discovered through user complaints weeks later.

## Comparisons & trade-offs

| Aspect | APNs (iOS) | FCM (Android) |
|---|---|---|
| Auth | JWT (p8 key) or cert, per team/topic | OAuth service account, per project |
| Collapse | apns-collapse-id | collapse_key (≤4 pending keys) |
| Priority | 10 immediate, 5 deferred | high / normal |
| Offline storage | Limited, latest per collapse | Up to 100 messages, TTL ≤4 weeks |
| Invalid token signal | 410 Unregistered | UNREGISTERED error |
| Silent push | content-available, throttled | data messages, doze constraints |

## Failure modes & traps
- Stale tokens never cleaned: wasted sends, throttling, misleading reach metrics.
- Sending sensitive content in the payload; lock-screen visibility and platform transit argue for IDs, not data.
- No collapse keys: offline users return to hundreds of redundant notifications.
- Treating push as guaranteed delivery for critical flows; always sync state on app open.
- High-priority abuse for marketing: platforms throttle and users disable notifications.
- One token assumed per user; multi-device and reinstalls require a proper registry.
- Retry storms against APNs/FCM on 5xx without backoff, worsening an outage.

## Interview follow-ups
**Q1: Design push for a chat app at 100M users.** Token registry, fan-out service with queues per platform, collapse by conversation, priority for messages vs silent sync, invalid-token cleanup, payload-as-pointer.
**Q2: User says notifications stopped. Debug path?** Token freshness, app notification permission, invalid-token deletions, provider responses, priority/TTL settings, device offline queue limits.
**Q3: How do you avoid notification spam for busy groups?** Collapse keys, server-side aggregation windows, per-user rate limits and preferences, digest notifications.
**Q4: Push vs WebSocket for in-app real-time?** WebSocket while app is foregrounded; push to wake/notify when backgrounded. Both feed the same sync mechanism.

## Deep dive — derivations, edge cases and decision rules

Push capacity planning starts from the observation that the provider connection is not the bottleneck; your token registry quality and your own fan-out pacing are. Let $D$ be targeted devices, $q$ the fraction of tokens that are stale, and $s$ the send rate your workers sustain per provider. A campaign takes at least $D/s$ seconds, and $qD$ of those sends are wasted on dead tokens that also pollute reach metrics. Collapse behaviour changes the effective message count for chat: if a conversation generates messages at rate $\mu$ while a device is offline for duration $\tau$, the device needs one collapsed notification rather than $\mu\tau$, so collapse keys convert an unbounded queue into a bounded one per conversation. The binding limit is distinct collapse keys pending per device, which caps how many conversations can each hold a pending summary:

$$T_{\text{campaign}} \geq \frac{D}{s}, \qquad \text{wasted sends} = qD, \qquad \text{pending} \leq \min(\text{conversations},\, K_{\text{max}})$$

TTL interacts with collapse in a way that is easy to get wrong: a short TTL on a collapsed summary means the summary can expire before the device returns, silently dropping the only signal that messages exist, whereas the underlying messages remain safe server-side. Priority is similarly a budget, not a label — platforms throttle apps that mark routine traffic high priority, so the scarce resource is the fraction of sends allowed to wake the device immediately, and spending it on marketing devalues it for messages.

**Second hypothetical example.** Suppose a food-delivery app sends order-status pushes to 3.5 million devices during a dinner peak, with a stale-token fraction of 4% and a sustainable provider send rate of 9,000 per second after pacing. The campaign floor is $3.5\text{M}/9{,}000 \approx 389$ seconds, about six and a half minutes, and roughly 140,000 sends go to dead tokens. If each stale send costs a worker slot for 80 ms including response handling, that is about 11,200 worker-seconds burned on devices that no longer exist. Sensitivity check: if the stale fraction doubles to 8% because a bad release forced reinstalls, wasted sends double to 280,000 and, worse, reported reach overstates true reach by the same margin, corrupting conversion analysis; if instead the send rate halves to 4,500 per second because the provider tightens throughput, campaign duration doubles to about 13 minutes, at which point order-status notifications arrive after the food does, so the correct response is prioritising in-flight orders over promotional sends rather than simply queueing everything longer.

Edge cases cluster around identity and consent. A device token can migrate between users when a phone is sold or an account switches, so a token must be bound to the current account session and unbound on logout, or the previous owner's messages appear on a stranger's lock screen. Notification permission can be granted, revoked, and re-granted with different alert styles, meaning server-side "push enabled" flags drift from OS truth and should be reconciled from client-reported authorisation status. Provisional or quiet delivery modes mean a push can be accepted and displayed without ever alerting, breaking naive open-rate attribution. Finally, payload size limits force truncation choices: putting a long message body in the payload risks provider rejection, so the pointer pattern is also a size-safety pattern.

Decision rules: if a notification's value decays within minutes, then set a TTL matched to that decay, because delivering stale alerts trains users to disable notifications entirely. If many events map to one conversation or order, then collapse by that entity ID, because the user needs one summary, not a buzz per event. If invalid-token responses exceed a small fraction of sends, then halt and audit the registry before scaling campaigns, because $q$ inflates both cost and reported reach. If a message must be seen to be safe, then never rely on push alone, because delivery is best-effort and the app must reconcile state on open.

### Sources
- [Apple Developer: Setting up a remote notification server](https://developer.apple.com/documentation/usernotifications/setting-up-a-remote-notification-server)
- [Firebase Cloud Messaging documentation](https://firebase.google.com/docs/cloud-messaging)

## Cheat sheet
- Tokens identify app installations; upsert on launch, delete on 410/UNREGISTERED.
- Collapse keys replace pending notifications per conversation/topic.
- Payload = pointer to data, not the data; delivery is best-effort.
- Priority/TTL per message type; high priority is a scarce budget.
- Fan out mass pushes over time to protect providers and your API.
- Multi-device registry keyed by user + device.
