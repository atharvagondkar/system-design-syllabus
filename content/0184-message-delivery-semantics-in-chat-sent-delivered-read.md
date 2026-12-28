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

## Deep dive — derivations, edge cases and decision rules

Watermark receipts work because read state in a conversation is almost always a prefix property: users read up to some point, rarely skipping. Formally, if messages carry per-conversation sequence numbers and a reader's read set is $\{1, \dots, m\}$, one integer $m$ encodes the whole set, so ack traffic per reader is $O(1)$ per batching interval instead of $O(\text{messages})$. The cost model flips for groups: a message to a group of size $G$ creates one stored record but up to $G$ delivered watermarks and $G$ read watermarks, so ack state grows as $O(G)$ per conversation while message storage grows as $O(1)$ per message. Aggregates such as "read by all" are the minimum watermark across members, and "read by $k$" is a count of watermarks at or beyond the message's sequence:

$$\text{read-by-all}(s) \iff \min_{i \in \text{members}} m_i \geq s, \qquad \text{read count}(s) = \left|\{i : m_i \geq s\}\right|$$

Batching interval $b$ trades tick latency for write load directly: with $A$ active readers acking at most once per interval, ack writes are bounded by $A/b$ per second regardless of message rate, which is why a busy group does not produce proportionally more ack writes than a quiet one once batching is in place. The subtlety is that watermarks must be monotonic per member; merging multi-device receipts takes the maximum, never the latest arrival, because a phone reconnecting with an older watermark must not drag ticks backwards.

**Second hypothetical example.** Consider a support-chat platform with 900,000 messages per day across 60,000 conversations, averaging 4 participants, and read receipts batched every 5 seconds while a conversation is open. Per-message read acks would generate up to $900{,}000 \times 3 = 2.7$ million ack writes daily; watermark batching caps acks by open-conversation time instead — if the average conversation is actively read for 12 minutes, that is at most $60{,}000 \times 3 \times 144 \approx 25.9$ million potential batches, but only batches where the watermark advanced are sent, so realistic ack writes fall to perhaps 1.1 million, and each is a tiny monotonic update. Sensitivity check: if group size doubles to 8 participants, per-message acking doubles to 5.4 million writes while watermark state per conversation merely doubles in width, not in write rate; if the batching interval halves to 2.5 seconds, worst-case ack writes double but tick latency improves by at most 2.5 seconds, a poor trade once users cannot perceive the difference. The design therefore scales with participants and patience, not with message volume.

Edge cases arise where the prefix assumption breaks. A user who jumps to a quoted message via search may "read" sequence 500 without reading 300–499, and a naive watermark marks the gap read, which matters in compliance contexts; products either accept the approximation or track sparse exceptions. Reactions and edits reference messages by ID, not sequence, so deleting a message must leave a tombstone occupying its sequence slot or watermarks stall. Read receipts in end-to-end encrypted chats are themselves sensitive metadata: the server learns reading patterns even without content, which some designs mitigate by delaying or coarsening receipts. Finally, a recipient who blocks the sender creates a semantic fork — messages may be accepted by the server yet never delivered — and the sender's ticks must not leak the block through a distinguishable state.

Decision rules: if conversations are large, then show aggregate read counts rather than per-member ticks, because $O(G)$ detail is both expensive and socially noisy. If tick latency under a few seconds is imperceptible, then batch aggressively, because ack writes fall as $1/b$ while perceived quality barely moves. If reads can be non-contiguous for legal or support reasons, then store explicit per-message receipts for that surface, because watermarks silently overstate what was read. If privacy settings disable read receipts, then suppress the watermark entirely rather than delaying it, because timing of a delayed receipt still leaks reading behaviour.

### Sources
- [RFC 6455: The WebSocket Protocol](https://www.rfc-editor.org/rfc/rfc6455.html)
- [Matrix Client-Server API specification](https://spec.matrix.org/latest/client-server-api/)

## Cheat sheet
- Sent = server persisted; delivered = device acked; read = read watermark passed it.
- Watermark acks (max seq per user/conversation) beat per-message acks.
- Client-generated IDs make send retries idempotent.
- Per-conversation server sequence numbers give order and sync gaps.
- Group ticks aggregate member watermarks.
- Push sent ≠ delivered; only device ack counts.
