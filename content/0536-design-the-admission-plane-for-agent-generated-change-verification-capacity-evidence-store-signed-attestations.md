---
title: 'Design the admission plane for agent-generated change: verification capacity, evidence store, signed attestations and backpressure from admission to generation (AWS/GCP/Azure)'
group: Latest — Dec 2026 update
order: 536
---
# Design the admission plane for agent-generated change: verification capacity, evidence store, signed attestations and backpressure from admission to generation (AWS/GCP/Azure)

> Agent infrastructure architecture · System Design

## Definition

The **admission plane** is the distributed system that decides, at fleet scale, which agent-generated changes enter the running estate: it queues candidates by risk tier and tenant, runs and records verification, stores evidence bundles content-addressed, issues and verifies signed approval attestations, and signals backpressure to generation when verification capacity saturates. It is distinct from the merge queue (0529, serialising admitted changes), the fleet control tower (0506, governing agents themselves), approval-queue maths in a harness (0422) and audit trails (0416): the admission plane is the waist between generation and running, capacity-planned around its scarcest verifiers — human reviewers first, then CI and judge models. Traffic/token admission control (load shedding, TPM buckets) is a different sense of "admission" and must not be conflated with change admission.

> Evidence note: triggered by a seed post (Gonçalo Borrêga, 2026-12-29, https://lnkd.in/p/dGG9D2u9); the intent → generation → admission → running frame is the author's synthesis. Corrected claims: MCP does not yet ship signed agent identity or mandatory destructive-action approval (SHOULD-level human-in-loop, untrusted annotations, OAuth names user/client; identity is roadmap), so attestation and approval are plane responsibilities, not protocol gifts. AAIF 89% = use-or-evaluating MCP among surveyed members. Uber background agent ≈15% of production PRs; Ramp ~74% merged share is company-reported. GitHub/LinearB/Faros figures are vendor telemetry with denominator traps (detectable-agent floor; p75 pickup wait; relative rises), correlational.

## Intuition

Generation is a fleet of taps; admission is the drain. Sizing the taps is easy and cheap. The design problem is the drain: it has heterogeneous servers (deterministic checks in seconds, judge models in minutes, humans in hours), strict correctness requirements (an admitted change must carry verifiable evidence), and failure semantics that differ by tier (a docs typo and a payments migration cannot share a fail-open policy). Design the drain first, then let its capacity set how wide the taps may open.

## How it works / Formal framework

- **Capacity-plan the verifiers with queueing maths.** For each tier, arrival rate $\lambda_t$ and service rate $\mu_t$ per verifier class give utilisation $\rho_t = \lambda_t / (c_t \mu_t)$. Human tiers must run at $\rho \lesssim 0.7$ or pickup wait explodes non-linearly; that wait, not review duration, is the measured bottleneck (LinearB p75 pickup 17.6h agentic vs 3.4h unassisted, vendor/customer-base, correlational).
- **Partition queues by risk tier and tenant.** Tier 2 (mandatory human sign) never queues behind Tier 0 bulk; per-tenant fairness prevents one fleet starving others; priority aging prevents Tier 1 starvation. Sampling for Tier 1 is deterministic on bundle hash with secret salt.
- **Evidence store: content-addressed, retention by policy pack.** Bundles (diff hash, check results, eval scores + dataset version, policy version, identities) stored by hash in object storage with WORM/retention lock where industry packs require it (finance/health longer, internal tools shorter). The store is append-only; revocation is a new record, never a delete.
- **Attestation service.** Issues signed attestations (human key via IdP-backed signing, policy key in KMS/HSM for auto-admit), verifies at merge/deploy path, publishes revocation list. Verification must be fast and cacheable (public keys + revocation epochs), because it sits on every merge.
- **Backpressure signals to generation.** Queue depth, pickup-wait p75 and verifier utilisation drive admission tokens for generation: WIP limits per fleet, priority shedding of low-value generation, and intent-level queueing (cheaper to wait before generating than to hold stale diffs whose evidence expires).
- **Policy packs per industry.** Evidence definition, retention, fail-closed vs fail-open, and signer requirements are versioned policy packs (code change vs support resolution vs claim vs KYC), evaluated by the policy engine; pack version is inside every bundle so historical admissions remain interpretable.
- **Consistency and latency envelopes.** Admission decision is strongly consistent per artefact (one bundle, one decision, compare-and-swap on state); evidence reads are eventually consistent for analytics but read-your-writes for the merge path. Tier 0 decision latency seconds; Tier 2 bounded by human SLA, with escalation, not by system latency.
- **Failure semantics by tier.** Tier 2 fails closed when attestation or evidence store is unavailable. Tier 0 may fail open only for classes whose escape cost is provably trivial — and that exception is itself a policy-pack decision, alarmed whenever exercised.

$$ \rho_t = \frac{\lambda_t}{c_t \, \mu_t} \qquad W_q \approx \frac{\rho}{c\mu - \lambda} \;\; \text{(M/M/c approximation; wait explodes as } \rho \to 1\text{)} $$

$$ \text{admission capacity} = \sum_t \min(\text{verifier capacity}_t,\; \text{policy-allowed throughput}_t) \qquad \text{generation WIP} \le f(\text{queue depth}, W_q^{p75}) $$

## Diagram

```text
Generation fleets (agents) --admission tokens / WIP limits--+
   | candidates + intent refs                               |
   v                                                        |
Admission plane                                             |
  Queue partitioned by tier x tenant                        |
   |-- Tier 0: deterministic checks + judge --> policy sign |
   |-- Tier 1: checks + sampled human sign                  |
   |-- Tier 2: checks + mandatory named human sign          |
   v                                                        |
Evidence store (content-addressed, WORM retention packs)    |
Attestation service (KMS/HSM keys, revocation epochs)       |
   | verify at merge/deploy                                 |
   v                                                        |
Running estate -- revert/invalidate --> revoke + demote ----+
Backpressure controller: queue depth + pickup p75 -> tokens-+
```

## Worked example

Hypothetical (illustrative numbers only): 5,000 agent PRs/week across 20 tenants. Tier mix 50/35/15. Tier 2 arrivals $\lambda_2 = 750$/week; a reviewer completes $\mu = 25$ deep reviews/week sustainably. For $\rho_2 \le 0.7$: $c_2 \ge 750 / (25 \times 0.7) \approx 43$ reviewers — the honest staffing number leadership must see, versus 30 at $\rho = 1$ where wait diverges. Tier 0/1 checks: 4,250 bundles/week × 6 min CI = 425 CI-hours/week, trivially parallel; judge-model scoring 4,250 × 40k tokens ≈ 170M tokens/week, priced as a verification line item, not hidden in generation cost. Evidence store: bundle ≈ 250 KB average (logs referenced, not inlined) → 1.25 GB/week, ~65 GB/year before replication; WORM retention 7 years for the finance pack, 1 year internal. Backpressure: pickup p75 > 24h cuts generation tokens 40% for lowest-priority fleets; intent queue absorbs the wait where nothing goes stale. Contrast with vendor telemetry for sanity, not sizing: GitHub reports >40% of PRs starting with a detectable agent first draft (110M in Sep 2026 alone, a floor); Faros reports median time-in-review +441.5% between low- and high-adoption periods in its customer base. Both confirm generation outrunning admission; neither sizes your plane.

## Failure modes

- **Single FIFO queue:** Tier 2 regulated changes wait behind bulk Tier 0; or bulk starves. Partition by tier and tenant.
- **Human tier at $\rho \approx 1$:** pickup wait explodes, reviewers rubber-stamp to clear queue, escape rate rises while dashboards show "throughput".
- **Evidence store as mutable database:** bundles edited after incidents; attestation verifies against altered evidence. Content-address + append-only + retention lock.
- **Attestation verification as bottleneck or bypass:** slow verify path gets cached away or skipped under pressure. Make verify cheap, local, and mandatory in the merge path.
- **Backpressure absent:** generation floods, PRs go stale, evidence expires, re-check storms multiply CI load exactly when the system is saturated.
- **Fail-open by accident:** plane outage silently admits Tier 2. Fail semantics are per-tier policy, tested by game days.
- **Policy pack drift:** evidence definitions change without versioning; historical admissions become uninterpretable in audit.
- **Conflating traffic admission with change admission:** rate-limiting requests does nothing for unverified change entering the estate.

## Decision table

| Situation | Design call | Why |
|---|---|---|
| Human tier $\rho > 0.85$ sustained | Add reviewers, widen proven Tier 0, or cut generation tokens | Wait and rubber-stamping are the only other outlets |
| Regulated tenant / irreversible class | Tier 2, fail closed, WORM retention pack | Audit and liability dominate latency |
| Evidence store unavailable | Tier 2 halt; Tier 0 per explicit policy exception + alarm | Silent fail-open destroys the waist |
| One tenant flooding generation | Per-tenant tokens + fairness queueing | Shared waist needs isolation |
| Judge model as only verifier for a class | Require deterministic floor + sampled human audit | Judges are signals, not signers |
| Outcome-priced vendor feed | Settle on attested, un-revoked admissions; clawback on revoke | Definition of outcome is the pricing model |

## Deployment — AWS / GCP / Azure

- **AWS:** SQS FIFO queues per tier/tenant (or Kinesis for ordering at scale), Step Functions / Lambda + ECS for check orchestration, S3 Object Lock (compliance mode) for evidence bundles, KMS with CloudHSM for policy signing keys, IAM Identity Center for human signer identity, EventBridge for revocation/backpressure signals, CloudWatch alarms on pickup-wait p75 driving token controller.
- **GCP:** Pub/Sub with ordering keys per tenant, Cloud Workflows + Cloud Run jobs for verification, Cloud Storage retention policies / bucket lock for evidence, Cloud KMS (HSM protection level) for signing, Identity Platform / Workspace IdP for signers, Cloud Monitoring + Pub/Sub push for backpressure.
- **Azure:** Service Bus queues/sessions per tier-tenant, Durable Functions + Container Apps for checks, Blob Storage immutable policies (time-based retention, legal hold) for evidence, Key Vault Managed HSM for signing keys, Entra ID for human identity, Event Grid for revocation signals, Azure Monitor alerts feeding the token controller.
- All three: keep attestation verification in the merge/deploy path (GitHub/GitLab checks + deploy gate), keys never leave KMS/HSM, evidence bundles content-addressed so any cloud's object store is interchangeable, and policy packs versioned in git with the pack hash inside every bundle.

## Sources

- Seed trigger: Gonçalo Borrêga, 2026-12-29, https://lnkd.in/p/dGG9D2u9 — frame only; statistics corrected inline.
- Primary: MCP specification, tools and authorization — SHOULD-level approval, untrusted annotations, identity roadmap. https://modelcontextprotocol.io/specification/draft/server/tools ; https://blog.modelcontextprotocol.io/posts/2026-07-28-release-candidate/
- Primary: AAIF "Turns One" (9 Dec 2026) — 89% use or are evaluating MCP. https://aaif.io/blog/aaif-turns-one-the-people-building-the-internet-of-agents ; Intercom per-outcome pricing https://www.intercom.com/pricing
- Vendor telemetry (labelled): LinearB https://linearb.io/library/engineering-benchmarks-and-research ; Faros https://www.faros.ai/blog/ai-acceleration-whiplash-takeaways ; Ramp https://builders.ramp.com/post/why-we-built-our-background-agent ; Uber https://www.uber.com/ie/en/blog/uber-swe-benchmark/
- Cross-links in this site: [merge queue and credential brokering](0529-design-parallel-cloud-coding-agent-sessions-ephemeral-clean-machines-credential-brokering-and-the-merge-queue.html), [control tower and evidence chain](0506-harness-vs-control-tower-fleet-governance-evidence-chain-and-kill-switches-above-per-run-h.html), [coding-agent harness approvals](0422-case-design-a-coding-agent-harness-sandbox-tools-memory-approvals.html), [audit trails](0416-audit-trails-and-accountability-for-agent-actions.html).
- Cross-site companions: product decision, https://atharvagondkar.github.io/ai-pm-syllabus/0526-the-admission-waist-as-a-product-decision-intent-generation-admission-and-running-verification-capacity-no-review.html ; engineering gate, https://atharvagondkar.github.io/ai-engineering-syllabus/0557-building-the-admission-gate-in-code-evidence-bundles-signed-approval-attestations-and-no-review-merge-tiers.html ; interview, https://atharvagondkar.github.io/ai-interview-questions/0332-agents-generate-10x-pull-requests-review-wait-tripled-no-review-merges-design-the-admission-waist.html
