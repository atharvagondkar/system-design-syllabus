---
title: 'Case: design an approve-before-publish content pipeline (draft states, version-bound approval, scheduler integration, idempotent publish, AI-label propagation) (AWS/GCP/Azure)'
group: 17 · Latest AI systems design
order: 542
---

# Case: design an approve-before-publish content pipeline (draft states, version-bound approval, scheduler integration, idempotent publish, AI-label propagation) (AWS/GCP/Azure)

> AI system design case · approval is a version-bound capability, not a button

## Definition

An **approve-before-publish content pipeline** is the system that turns a
human's note or idea into a scheduled public post through an AI drafting
step, while guaranteeing four properties a naive "generate → post" script
does not: (1) **nothing publishes that a named human did not approve in its
exact final form** — approval binds to a content hash, so any later edit
invalidates it; (2) **publishing is idempotent** — retries, worker crashes
and ambiguous provider timeouts cannot produce duplicate posts;
(3) **disclosure metadata propagates** — the AI-generated label decided at
draft time survives approval, scheduling and the provider API call, and
fails closed where a channel cannot carry it; (4) **every transition is
auditable** — who approved what version, under which policy, and what the
provider returned.

This page is only that composition. The parts are already taught — link,
don't re-teach:
[Human-in-the-loop design: approvals, interrupts, escalation](0363-human-in-the-loop-design-approvals-interrupts-escalation.html),
[Annotation and human-review pipeline design](0487-annotation-and-human-review-pipeline-design-sampling-sla-and-reviewer-quality.html),
[Task queues and background job systems](0145-task-queues-and-background-job-systems.html),
[Sandbox, approval and permission planes](0509-sandbox-approval-and-permission-planes-separating-boundary-judgement-and-rules-at-system-s.html),
[Eval system design: offline, online and shadow pipelines](0381-eval-system-design-offline-online-and-shadow-pipelines.html)
and the transparency plane in
[Design EU AI Act compliance architecture](0530-design-eu-ai-act-high-risk-compliance-architecture-risk-tier-routing-record-keeping-human-oversight-data-gover.html).
The genuine gap: none of those designs the *content-publishing* composition
— draft states, version-bound approval, scheduler/Buffer-style integration,
idempotent publish to a third-party social API, and AI-label propagation.

> Provenance and honesty note: prompted by a build-in-public post (Veer
> Adyani, seed link in Primary sources; framing only, nothing copied, author
> claims unverified) describing a voice guide built from scraped creator
> posts, a self blind test catching 3/12 AI posts, and a phone approve/skip
> app publishing approved drafts via Buffer. Two legs of that seed must
> **not** be copied as designed: bulk scraping other creators (LinkedIn's
> User Agreement §8.2 and X's terms prohibit scraping/automated collection
> outside published interfaces, aggregators included on LinkedIn's reading —
> see Primary sources), and publishing in another named person's voice
> without consent/disclosure (impersonation-adjacent). The defensible
> system designed here drafts in the **account holder's own voice from
> their own notes and lawfully obtained corpus**, with genuine human
> approval of the exact text. The 3/12 figure is not evidence of
> indistinguishability — it is statistically compatible with chance-level
> detection and its false-positive count was never reported; that analysis
> belongs to the eval pages, not this case. All numbers below are
> hypothetical and labelled.

## Intuition

The demo version is three boxes: note → LLM draft → approve button → post.
Every production failure hides in the arrows. The approver approved
version 3, but a regeneration quietly replaced the text before the
scheduler fired — so version 4 published under version 3's approval. The
publish call timed out, the worker retried, and the post went out twice.
The AI-generated toggle was set in the draft UI but the scheduler payload
dropped it, so the post shipped unlabelled on the one channel that
supported a native label. The approval sat in a queue for nine days and
published a take on news that had since reversed. None of these is an LLM
quality problem; all four are state, identity and idempotency problems.
Design those first and the model becomes a replaceable drafting component
behind a contract.

## Requirements and non-goals

Functional: capture idea/note (phone-first), generate one or more drafts in
the owner's voice, present the **exact** candidate text (with diff against
the note and provenance: model, voice-guide version, sources used),
approve / skip / request-changes, schedule into a queue with timezone and
rate-limit awareness, publish through an official integration (a scheduler
such as Buffer, or the platform's official API), record the provider post
ID, and support retraction/edit-where-supported.

Non-goals, stated in the design review so they cannot creep back:
no automated engagement (likes, comments, follows, DMs — the behaviour
both platforms' automation rules actually prohibit); no drafting in a
third party's identifiable voice for publication; no scraped corpus —
voice-guide training data comes from the owner's own exports or consented
sources; no auto-approve path, including "approve all" bulk actions that
never render the text.

Scale assumption (hypothetical): one to a few hundred accounts, tens of
posts per account per day at most. This is a correctness-and-audit system,
not a throughput system; a single well-modelled queue beats a streaming
platform. The hard constraints are external: provider rate limits (for
example Buffer documents a 50 posts/24h LinkedIn limit), token expiry,
and channels that differ in what disclosure they can carry.

## Architecture

```text
 phone / web capture          drafting service            review app
 note + intent + channel  ->  voice guide (versioned)  -> exact text + diff
                              LLM draft v1..vn            + provenance
                                    |                     approve/skip/edit
                                    v                           |
                              draft store (immutable versions)  v
                              state machine + approval record (hash-bound)
                                    |
                                    v
                              scheduler / outbox  --claim+lease-->  publisher worker
                              (due time, tz, rate budget)           | idempotency key
                                                                    v
                                              official API / Buffer queue
                                                                    |
                              audit log  <--- provider post ID / error / label receipt
```

Three separations do the work. **Drafting is separated from approval**:
the LLM can regenerate freely, but each regeneration is a new immutable
version and only a version can be approved. **Approval is separated from
publishing**: approval creates a schedulable intent; a publisher worker
executes it later under lease, so approval UX never blocks on provider
latency. **Intent is separated from effect**: the outbox row records what
*should* publish; the provider post ID records what *did* — reconciliation
compares the two instead of assuming.

## Draft states and version-bound approval

| State | Meaning | Allowed next |
|---|---|---|
| `idea` | Note captured, no draft yet | `drafting`, `skipped` |
| `drafting` | Generation in flight | `in_review`, `idea` (failed) |
| `in_review` | A version awaits a human decision | `approved`, `changes_requested`, `skipped` |
| `changes_requested` | Human edited or asked for regeneration | `drafting` (new version) |
| `approved` | Exact version hash approved by named approver | `scheduled`, `expired` |
| `scheduled` | In outbox with due time and channel | `publishing`, `expired`, `cancelled` |
| `publishing` | Worker holds lease, provider call in flight | `published`, `publish_failed`, `scheduled` (retry) |
| `published` | Provider post ID recorded | `retracted` |
| `publish_failed` | Terminal or awaiting human decision | `scheduled` (manual retry), `cancelled` |
| `skipped` / `expired` / `cancelled` | Terminal, never publishes | — |

Approval binds to content, not to the draft row:

$$
\text{approval} = (\text{version\_id},\; H,\; \text{approver},\; t,\; \text{policy\_version}), \qquad
H = \text{SHA-256}(\text{normalised text} \,\|\, \text{media hashes} \,\|\, \text{channel} \,\|\, \text{label flags})
$$

The publisher recomputes $H$ from the payload it is about to send and
refuses on mismatch — defence in depth against a buggy scheduler mutating
text (link-shortening, hashtag injection, truncation) after approval. Any
edit, including a one-character fix by the approver themselves, creates a
new version that needs its own approval; the UI makes re-approval one tap
*after rendering the diff*, which keeps the guarantee without training
users to bypass it. Approvals also carry a **TTL**: an approval older than
a policy window (hypothetical: 72 hours for topical content, longer for
evergreen) expires back to `in_review` instead of publishing stale takes.
Expiry is a state transition with a notification, never a silent drop.

Approval fatigue is a designed-against failure, not a user flaw: show one
draft at a time with the full text, no pre-checked approve, edit distance
between draft and approved text logged as a health metric (a queue where
100% of drafts are approved unedited in under two seconds each is a
rubber stamp, and the metric should alarm — see the review-queue design in
0363/0487, linked above).

## Idempotent publish to an unreliable third party

The publisher is where duplicates are born: the provider may accept the
post and the response may still be lost. The design treats publish as an
at-least-once worker driving an exactly-once *effect*:

- **Idempotency key** per intent:
  `key = account_id ‖ channel ‖ H ‖ scheduled_slot`. Retries of the same
  approved version for the same slot reuse the key; a deliberate repost is
  a new slot and therefore a new intent requiring its own approval.
- **Outbox + lease**: the scheduler writes the intent row in the same
  transaction as the `approved → scheduled` transition; workers claim due
  rows with a lease and heartbeat, so a crashed worker's row is reclaimable
  without two workers publishing concurrently.
- **Ambiguous timeout handling**: on timeout or 5xx after the request was
  sent, do **not** blind-retry. First reconcile: query the provider (or the
  scheduler's queue/sent list) for an existing post matching the key or
  content hash in the window. Found → record its ID, mark `published`.
  Not found after the provider's consistency window → retry with backoff.
  Providers without a lookup API get a longer reconciliation delay and a
  human-review dead-letter path rather than a duplicate.
- **Rate budget as a resource**: per-account, per-channel token bucket
  sized under the provider limit; the scheduler spreads a burst of
  approvals across slots instead of firing them into a 429. 429s back off
  with jitter and never consume the approval TTL silently — expiry checks
  run against the rescheduled time.
- **Token lifecycle**: OAuth tokens in a secrets manager, least-scope
  (publish-only where the platform allows), refresh-ahead-of-expiry, and a
  `publish_failed: auth` state that notifies the owner instead of retrying
  a dead token for days.

Worked hypothetical: without idempotency, if 2% of publish calls time out
ambiguously and every timeout is retried once, roughly 2% of posts
duplicate — at 30 posts/day that is a visible duplicate about every other
day. With key + reconciliation, duplicates require both a lost response
*and* a failed lookup, and the residual risk is a dead-letter for a human,
not a public double-post. The maths is trivial; the discipline is refusing
the blind retry.

## AI-label propagation

Disclosure is metadata with the same lifecycle as the text. At draft time
the system records `ai_generated: true`, the drafting model and guide
version, and the disclosure policy decision (label required / in-text
disclosure / human-review exception claimed). That record is inside the
approval hash, so it cannot be stripped after approval without invalidating
it. At publish time the publisher maps it to whatever the channel supports
and records the receipt:

| Channel reality (per verification dossier) | Publisher behaviour |
|---|---|
| Scheduler toggle passed to network (Buffer: X original posts, Instagram, TikTok video, YouTube Shorts) | Set the flag in the API payload; store provider acknowledgement |
| No native label accepted (LinkedIn text posts via Buffer) | Require the policy's fallback — in-text disclosure where warranted — decided *before* approval, visible in the reviewed text |
| Label required by policy but channel cannot carry any form | **Fail closed**: block scheduling, surface to owner; never silently publish unlabelled |

Regulatory framing, kept honest: EU AI Act Article 50 has applied since
2 August 2026; deployers must disclose AI-generated text published to
inform the public on matters of public interest *unless* it underwent
human review with a person holding editorial responsibility — which is
exactly what a genuine version-bound approval establishes, and exactly
what a rubber stamp does not. The pipeline therefore logs the review
evidence (approver, time-on-review, edit distance) as part of the audit
record. This is general information, not legal advice; the design point
is that disclosure policy is enforced by the state machine, not by hoping
the drafter remembers.

## Data model (sketch)

`ideas(id, account, note, intent, channel, created_at)` ·
`draft_versions(id, idea_id, version_no, text, media_refs, model, guide_version, label_flags, content_hash, created_at)` — immutable, insert-only ·
`approvals(id, version_id, content_hash, approver, policy_version, approved_at, expires_at)` ·
`publish_intents(id, version_id, idempotency_key UNIQUE, channel, due_at, state, lease_owner, lease_until, attempts)` ·
`publish_results(intent_id, provider_post_id, label_receipt, raw_response_ref, published_at)` ·
`audit_log(seq, entity, transition, actor, payload_hash, at)` — append-only.
The unique constraint on `idempotency_key` is the last line of defence:
even a buggy double-claim cannot create two intents for one approved slot.

## Failure modes

| Failure | Design answer |
|---|---|
| Regeneration after approval | New version, approval hash mismatch, publish refused |
| Scheduler mutates text (shortener, truncation) | Publisher recomputes $H$ on final payload, refuses on mismatch |
| Ambiguous provider timeout | Reconcile by key/hash before any retry; dead-letter, never blind-retry |
| Duplicate claim by two workers | Lease + unique idempotency key; loser sees constraint violation |
| Approval queue goes stale | Approval TTL → back to review with notification |
| Rubber-stamp approvals | One-at-a-time exact-text UI; edit-distance / time-on-review alarms |
| Label dropped by integration | Label inside approval hash; receipt stored; fail closed if uncarriable |
| Token expiry mid-queue | Refresh-ahead; `publish_failed: auth` notifies owner, pauses queue |
| Provider rate limit | Per-channel token bucket under the limit; jittered backoff |
| Voice guide drifts / model swap | Guide and model version pinned per draft; provenance shown at review |
| Corpus provenance challenged | Own/consented corpus only, source recorded per guide version; no scraping leg |

## When not to build this

A solo creator posting a few times a week should use the scheduler's own
drafts/approval features (noting approval workflows may be a paid-team
feature — in the seed's stack, Buffer's require-approval flow is Team-plan,
so the approve/skip gate lived in the owner's app before handoff, which is
fine if the approval is real). Build the pipeline when multiple accounts,
channels, approvers or compliance duties make the audit trail and
idempotency guarantees worth owning — or when the drafting step is
productised for other users, at which point corpus consent, per-tenant
token isolation and label policy become the product, not features.

## Deployment — AWS / GCP / Azure

| Component | AWS | GCP | Azure |
|---|---|---|---|
| Capture + review app API | API Gateway + Lambda / ECS | Cloud Run + API Gateway | Container Apps + API Management |
| Drafting (LLM) | Bedrock | Vertex AI (Gemini) | Azure OpenAI / Foundry |
| Draft/version store | DynamoDB or RDS PostgreSQL | Firestore or Cloud SQL | Cosmos DB or Azure SQL |
| Scheduler / outbox | EventBridge Scheduler + SQS | Cloud Scheduler + Pub/Sub / Cloud Tasks | Logic Apps / Service Bus + timer trigger |
| Publisher worker | Lambda / ECS task with lease in DB | Cloud Run job | Container Apps job / Functions |
| Secrets (OAuth tokens) | Secrets Manager | Secret Manager | Key Vault |
| Audit log + metrics | CloudWatch Logs, S3 Object Lock | Cloud Logging, BigQuery | Log Analytics, immutable Blob storage |
| Human notifications | SNS / SES | Pub/Sub + FCM | Notification Hubs / ACS |

Equivalents by component, not clones. No managed service provides
version-bound approval or cross-provider idempotent social publishing —
the state machine, hash binding, reconciliation and label policy are yours
on every cloud; verify current service names, tiers and regional
availability before committing.

## Follow-ups

- Two approvers required for high-risk channels — how does the state
  machine change? (Quorum on the same hash; second approval after an edit
  approves a different version and must not count.)
- The provider offers no post lookup for reconciliation — what is your
  duplicate-risk budget and dead-letter UX?
- A post must be retracted after a factual error — what does the audit log
  need to prove, and which channels even support deletion via API?
- Approval TTL vs evergreen queue: how do you classify topicality without
  another LLM judgement silently gating publication?
- Metrics that prove the gate is real: edit distance distribution,
  time-on-review, skip rate, expiry rate — and what alarm thresholds?

## Cheat sheet

Approve the hash, not the row. Any edit is a new version needing its own
approval. Publish through an outbox with a unique idempotency key, lease,
and reconcile-before-retry — never blind-retry an ambiguous timeout.
Disclosure metadata lives inside the approval hash, maps to each channel's
real label support, and fails closed. Own voice, own corpus, official
APIs, no automated engagement. The LLM is the replaceable part; the state
machine is the product.

## Primary sources

- Seed (framing only, claims unverified): Veer Adyani,
  https://lnkd.in/p/d_gmMCUX
- LinkedIn prohibited-software / User Agreement §8.2 summary:
  https://www.linkedin.cn/help/learning/answer/a1341387
- Buffer LinkedIn integration and limits:
  https://support.buffer.com/articles/using-linkedin-with-buffer-K7tRkGD3mH
- Buffer approval workflow (Team plan):
  https://support.buffer.com/articles/managing-and-approving-draft-posts-57li7M8tDA
- Buffer AI-generated flag support by network:
  https://support.buffer.com/articles/flagging-posts-as-ai-generated-in-buffer-V7jAnzYJ5n
- EU AI Act Article 50 text: https://www.aigolex.com/ai-act/en/article/50
- Georgetown / PNAS blind-test report (humans 58.6% correct, X at chance):
  https://mccourt.georgetown.edu/news/mccourt-faculty-find-people-struggle-to-tell-ai-from-human-political-posts/
