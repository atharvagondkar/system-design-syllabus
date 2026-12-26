---
title: Notification system family
group: 16 · Case playbooks & pattern recognition
order: 327
---
# Notification system family

## Prompt, objective, constraints
Design a notification system: product events trigger push, email, SMS, and in-app notifications to millions of users, respecting preferences, quiet hours, and provider limits. Objective: fan-out architecture, deduplication, prioritisation, deliverability, and user controls. Constraints: transactional messages (OTP, receipts) are latency-critical and must not queue behind marketing blasts; providers (APNs/FCM, email, SMS) have quotas and failure modes; duplicate or spammy notifications destroy trust and app installs.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| event producers    |     | preference +       |     | APNs/FCM/email/SMS |
|                    | --> | dedupe             | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- delivery receipts ----+
```

## Clarifying questions
Channels and volumes per channel? Transactional vs marketing mix and latency SLOs? Preference model: per-category opt-in/out, quiet hours, frequency caps? Templates/localisation? Delivery tracking and analytics needs? Scheduled/delayed notifications? Compliance: consent records, unsubscribe, regional rules?

## Structure
Event producers → notification API/queue → preference and policy check → template rendering/localisation → per-channel dispatchers with provider adapters → delivery receipts and analytics. Supporting: device token registry, user preference store, rate limiters per provider/user, dead-letter queues, campaign scheduler, in-app inbox store.

## Quantified model solution
Hypothetical: 100M users, 1B notifications/day across channels ≈ 11,600/s average, campaign peaks 10×. Separate priority lanes: transactional queue with reserved capacity and p99 dispatch under 5 s; marketing lane throttled to provider quotas and user frequency caps. Device tokens: 150M tokens with platform, app version, last-seen; invalid-token feedback from APNs/FCM prunes registry continuously — sending to dead tokens wastes quota and hurts sender reputation.

Deduplication: idempotency key per (event, user, channel) with a dedupe store TTL of hours-days, because producers retry and events duplicate. Collapse keys/coalescing: multiple likes become "Alice and 12 others liked your post" — aggregation window per category reduces volume and annoyance. Preference check order: global opt-out → category preference → quiet hours (user timezone) → frequency cap → channel fallback (push failed → in-app inbox; critical alert → SMS). Provider management: connection pooling to APNs (HTTP/2), FCM batching, email via SES/SendGrid-class providers with bounce/complaint webhooks suppressing bad addresses, SMS via aggregators with per-country routing and cost controls (SMS at ~$0.01-0.05/message makes channel choice an economic decision; OTP fallbacks priced explicitly).

Scheduling: delayed notifications in a time-partitioned store or delay queue, re-checked against preferences at send time, not schedule time. Analytics: sent/delivered/opened events streamed to aggregation; per-campaign and per-template metrics; holdout groups to measure incremental value of marketing sends.

Template and content governance is its own subsystem: versioned templates with localisation, preview rendering, approval for marketing copy, and link tracking that respects privacy rules. Send-time optimisation and channel selection can be model-driven, but guardrails — caps, quiet hours, opt-outs — remain hard constraints the model cannot override. Deliverability operations monitor bounce/complaint rates, sender domain authentication (SPF/DKIM/DMARC), and provider reputation dashboards, because a single spammy campaign can throttle transactional email sharing the domain. Separating transactional and marketing sending domains/IP pools protects receipts and OTPs from campaign reputation damage.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| Single queue all traffic | simplicity | marketing blast delays OTP |
| Priority lanes per class | SLO isolation | capacity planning complexity |
| Push-first with fallback | cost, immediacy | token churn, OS throttling |
| SMS for critical only | reach, reliability | per-message cost, fraud (SMS pumping) |
| Immediate send | freshness | notification fatigue |
| Digest/coalescing | user experience, volume | latency for time-sensitive items |
| In-app inbox as record | persistence, audit | storage, read-state sync |

## Scaling and cloud mapping
Stateless dispatchers scaled per channel; queues partitioned by priority and provider. AWS: SQS priority queues, SNS/SES/Pinpoint, DynamoDB token/preference stores, EventBridge scheduler. GCP: Pub/Sub, FCM, Cloud Tasks, Firestore/Bigtable. Azure: Service Bus, Notification Hubs, Communication Services, Cosmos DB. Multi-region: send from user-home region for latency/compliance; preference store replicated with strong reads for opt-outs — an unsubscribe must take effect everywhere promptly.

## Failure modes & traps
Marketing campaign starving transactional lane. Duplicate sends from producer retries without idempotency keys. Stale device tokens and email addresses degrading deliverability/reputation. Quiet-hours computed in server timezone instead of user timezone. Preference check only at enqueue, so an opt-out during queue delay is ignored. SMS pumping fraud draining budget via fake signups. No frequency cap: five teams each sending "occasionally" equals daily spam.

## Interview follow-ups
**Q: OTP must arrive in seconds during a campaign?** A: Reserved transactional lane, provider capacity headroom, fallback channel, latency alerting per lane.
**Q: User opted out mid-campaign?** A: Preference re-check at dispatch; suppression lists updated in near real time.
**Q: Exactly-once notification?** A: At-least-once delivery plus dedupe keys and collapse semantics; true exactly-once across providers is not available.
**Q: Measure notification value?** A: Holdout groups, incremental conversion/retention, opt-out and uninstall guardrails per campaign.
**Q: Provider outage?** A: Queue with TTL (stale notifications dropped, not delivered late), secondary provider for critical channels.

## Rubric & closing
Strong answers isolate priority lanes, dedupe, respect preferences at dispatch, and manage provider quotas/reputation. Closing: "Events enter priority lanes — transactional isolated from marketing — pass preference, quiet-hour, and frequency-cap checks at dispatch, and fan out through per-channel adapters with provider-aware throttling. Idempotency keys and coalescing prevent duplicates and spam, token/address hygiene protects deliverability, and stale messages expire instead of arriving late. Analytics with holdouts keep volume honest against user value."

## Cheat sheet
- Priority lanes: OTP/receipts never queue behind campaigns.
- Idempotency key per event-user-channel; collapse/coalesce social notifications.
- Preferences + quiet hours (user TZ) checked at dispatch time.
- Token/bounce hygiene protects quota and sender reputation.
- SMS priced per message: critical fallback only, guard against pumping fraud.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
