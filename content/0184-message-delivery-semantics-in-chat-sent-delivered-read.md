---
title: Message delivery semantics in chat: sent/delivered/read
group: 9 · Real-time & geo
order: 184
---
# Message delivery semantics in chat: sent/delivered/read

## Definition
Chat delivery semantics define the states a message passes through and what each tick means: sent (server accepted and persisted the message), delivered (recipient's device received it), read (recipient viewed it, generating a read receipt). Each state is an acknowledgement flowing back to the sender, and the system must handle offline recipients, multiple devices, out-of-order acknowledgements, and privacy settings for read receipts.

## Intuition
Ticks are promises. One tick says "the server has it, you can close the app". Two ticks say "their phone has it". Blue ticks say "they saw it" — socially loaded enough that products let users disable them. Each promise requires an acknowledgement path, and the engineering is making those acks reliable and cheap without a write storm per message per recipient.

## Diagram

```
[Sender] --> [Server: seq per conversation] --> [Recipient devices]
   sent ^            | delivered ack (watermark)      |
        +------------+--------- read ack -------------+
```

## How it works / Formal theory
Send path: client generates a client message ID (UUID) for idempotency, sends to server; server persists with a server sequence number per conversation, acks `sent` with that sequence. Delivery: server pushes via WebSocket if recipient online, else queues and sends push notification; recipient client acks receipt (possibly batched, and only after persisting locally) → `delivered`. Read: client sends read receipt with the highest sequence read in the conversation (a watermark, not per-message) → all messages ≤ that sequence are read. Watermark acks are the key efficiency: one number summarises thousands of messages.

```
message states: sending -> sent(seq) -> delivered -> read
read receipt = max seq read per (user, conversation)  # monotonic watermark
group chat: delivered/read = per-member watermarks; UI shows aggregate
  (e.g. read by all / read by N) computed from member watermarks
```

Ordering uses per-conversation sequence numbers assigned by the server (single writer per conversation or partitioned by conversation ID). Offline sync: client reconnects with last-seen sequence per conversation, server streams the gap. Multi-device: delivered means at least one device (or all, product choice); read on any device marks read everywhere via sync. End-to-end encryption changes server visibility but not ack semantics: acks are metadata outside the encrypted payload.

## Worked example
Hypothetical: a chat service handling 1 billion messages/day (~11.6k/sec average, 50k/sec peak). Per-message delivered+read acks as individual writes would triple write load. With watermark receipts batched every few seconds per active conversation, ack writes drop by an order of magnitude. Group of 500 members: one message, delivered state tracked as 500 member watermarks in a compact structure; "read by all" computes from the minimum watermark. Storage: messages retained server-side for sync (say 30 days hot) at 1 KB average = 30 TB before replication; media stored separately as blobs with references. A recipient offline for a week reconnects and syncs by sequence gap per conversation, receiving only missed messages.

Edited and deleted messages complicate ticks: an edit after read should not reset read state, and delete-for-everyone must propagate tombstones to devices that already delivered or read the message, within a time window the product defines. These operations ride the same sequence/sync machinery as messages, as events in the conversation stream.

Channels and broadcast lists simplify semantics: no per-recipient read receipts, only view counts. Choosing weaker semantics deliberately for large audiences avoids ack traffic and privacy concerns, while one-to-one and small-group chats keep full ticks where users expect them.

## Comparisons & trade-offs

| Ack design | Write load | Precision | Notes |
|---|---|---|---|
| Per-message acks | Highest | Exact per message | Simple, expensive in groups |
| Watermark (max seq) | Low | Exact if reads are in-order | Industry standard |
| Batched acks | Low | Delayed ticks | Combine with watermarks |
| No read receipts | Lowest | None | Privacy mode / channels |
| Delivered = push accepted | Low | Misleading | Push is best-effort, not receipt |

## Failure modes & traps
- Marking delivered when push was sent rather than when the device acked; ticks lie.
- Read receipts sent per message in large groups creating ack storms.
- Non-monotonic watermarks from multi-device races making ticks go backwards.
- Client message IDs not idempotent: retry after timeout duplicates the message.
- Sequence gaps from failed sends blocking read watermarks; handle with tombstones/skip logic.
- Read-receipt privacy settings ignored in group chats or via last-seen side channels.

## Interview follow-ups
**Q1: Design ticks for group chat with 1,000 members.** Per-member delivered/read watermarks, aggregate display (read by N/all), batched ack propagation, cap detailed per-member info to smaller groups.
**Q2: Message shows sent but recipient never receives it. Causes?** Delivery queue/push failure, recipient device ack lost, sequence gap blocking sync; debug via message ID tracing across send/store/deliver/ack stages.
**Q3: How does offline sync work efficiently?** Client presents last sequence per conversation; server streams gaps; large gaps fall back to recent-history fetch with pagination.
**Q4: E2E encryption impact on delivery semantics?** Server routes ciphertext and metadata acks; delivered/read receipts remain, content-based features (search, moderation) move to clients.

## Cheat sheet
- Sent = server persisted; delivered = device acked; read = read watermark passed it.
- Watermark acks (max seq per user/conversation) beat per-message acks.
- Client-generated IDs make send retries idempotent.
- Per-conversation server sequence numbers give order and sync gaps.
- Group ticks aggregate member watermarks.
- Push sent ≠ delivered; only device ack counts.
