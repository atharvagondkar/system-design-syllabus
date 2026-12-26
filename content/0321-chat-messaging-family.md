---
title: Chat / messaging family
group: 16 · Case playbooks & pattern recognition
order: 321
---
# Chat / messaging family

## Prompt, objective, constraints
Design chat/messaging (1:1 and group): send/receive messages in near real time, delivery and read receipts, offline delivery, message history sync across devices, typing/presence indicators. Objective: connection tier at scale, per-conversation ordering, durable storage, and sync semantics. Constraints: messages must not be lost once acknowledged; ordering matters within a conversation, not globally; mobile clients disconnect constantly and must catch up efficiently.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| mobile/web clients |     | WebSocket gateways |     | conversation log + |
|                    | --> |                    | --> | fan-out            |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- offline sync / push wake-up ----+
```

## Clarifying questions
Group size limits (small groups vs broadcast channels)? End-to-end encryption required? Media attachments and size limits? Retention/history depth and search? Delivery guarantees and receipt semantics? Multi-device sync and conflict rules? Presence/typing fidelity vs cost? Scale: DAU, messages/day, concurrent connections?

## Structure
Connection tier: WebSocket gateways holding persistent connections, routing via a session registry (user → gateway). Message path: client → gateway → message service → durable store (per-conversation log) → fan-out to recipients' gateways or push notifications (APNs/FCM) when offline. Supporting: ID/sequence assignment per conversation, media in object storage, presence service with TTL heartbeats, sync API based on cursors.

## Quantified model solution
Hypothetical: 100M DAU, 10B messages/day ≈ 116k msg/s average, 350k peak. Concurrent connections at peak 20M; at 100k connections per gateway node (memory ~10-20 KB/connection plus buffers), ~200-400 gateway nodes. Storage: 10B × 300 B (ciphertext/metadata/index) = 3 TB/day; with RF=3 and indexes, plan ~10 TB/day growth — retention tiers and cold storage are mandatory, and per-conversation partitioning keeps queries local.

Ordering: assign a monotonic sequence number per conversation at write time (single-writer partition or sequencer per conversation); clients render by sequence, fill gaps via sync. Message IDs are client-generated UUIDs for idempotent resend after disconnect — server dedupes on (sender, client_msg_id). Delivery states: sent (stored), delivered (recipient device ack), read (explicit receipt), each a lightweight event, batched where possible. Offline sync: client presents last-seen sequence per conversation; server streams the delta; push notifications carry only a wake-up hint, not content, especially under E2EE. Group fan-out: write once to the conversation log, notify members; for very large groups/channels, read-time pull with unread counters instead of per-member copies. Presence: heartbeat every 30-60 s into a TTL store; typing indicators are ephemeral pub/sub, never persisted.

Media messages follow a separate path: client uploads encrypted blobs to object storage with resumable chunks, sends the reference and keys inside the message, and recipients fetch lazily with CDN caching for unencrypted deployments. Message search, where not E2EE, is an indexing pipeline over the conversation log with per-user authorisation at query time; under E2EE it moves on-device. Abuse handling differs by encryption posture: metadata signals, user reports with voluntarily disclosed content, and rate limits on new-account outreach. Backups and device migration are product-defining: encrypted backup with user-held keys, or server-side history with clear privacy trade-offs, must be decided before launch because retrofitting either is painful.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| WebSocket gateways | bidirectional real time, mobile | connection state management |
| Long polling / SSE | simpler, firewall-friendly | latency, overhead at scale |
| Write fan-out per member | fast inbox reads, small groups | huge groups, storage blow-up |
| Conversation log + pull | large groups, single copy | unread/inbox computation |
| Server-side plaintext + search | features, moderation | privacy; E2EE forbids it |
| E2EE (Signal-style) | privacy guarantee | search, recovery, multi-device complexity |
| Push via APNs/FCM | battery, offline reach | provider limits, no content guarantee |

## Scaling and cloud mapping
Gateways are stateful but replaceable: registry in Redis/etcd-like store, consistent hashing by user, graceful drain on deploy. Message store partitioned by conversation ID (Cassandra/DynamoDB/Bigtable class) for append + range scan. AWS: ALB/NLB + ECS gateways, DynamoDB, SQS/Kinesis, S3 media, SNS for push. GCP: GKE gateways, Bigtable/Firestore, Pub/Sub, Cloud Storage, FCM. Azure: AKS, Cosmos DB, Event Hubs/Service Bus, Blob storage, Notification Hubs. Multi-region: home-region per conversation with async replication; roaming users connect to nearest gateway, routed to conversation home.

## Failure modes & traps
Acknowledging before durable write, then losing messages in a crash. Duplicate delivery after reconnect without client-ID dedupe. Ordering by wall-clock timestamps across devices. Presence write storms from heartbeats hitting the primary store. Group fan-out explosion for a 100k-member channel treated like a small group. Push notification as the delivery mechanism rather than a hint. Gateway deploys dropping millions of connections simultaneously — drain gradually with client jittered reconnect.

## Interview follow-ups
**Q: Message ordering with concurrent senders?** A: Server-assigned per-conversation sequence at accept time; clients reconcile optimistic local order to server sequence.
**Q: Exactly-once delivery?** A: At-least-once transport + idempotent client dedupe by message ID; receipts make state observable.
**Q: E2EE impact on design?** A: Server stores ciphertext, no server search/moderation of content, key management and multi-device key sync become core subsystems.
**Q: Read receipts at scale?** A: Batch and throttle, per-conversation high-water marks instead of per-message events for groups.
**Q: Gateway region dies?** A: Clients reconnect elsewhere with backoff; session registry rebuilds; stored messages unaffected, sync fills gaps.

## Rubric & closing
Strong answers size the connection tier, sequence per conversation, dedupe resends, and treat push as a hint. Closing: "Clients hold WebSocket connections to a gateway tier; messages are sequenced and durably logged per conversation, fanned out to online members, and synced by cursor to offline ones, with push as a wake-up. Idempotent client IDs make retries safe, presence is TTL-based and ephemeral, and large groups switch from fan-out to pull. Scale comes from partitioning by conversation and keeping gateways replaceable."

## Cheat sheet
- Per-conversation sequence numbers; never global order or wall clocks.
- Client message IDs + server dedupe = safe retries.
- 20M connections ≈ hundreds of gateway nodes at ~100k each.
- Push = wake-up hint; sync by cursor delivers content.
- Presence/typing ephemeral with TTL; receipts as high-water marks.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
