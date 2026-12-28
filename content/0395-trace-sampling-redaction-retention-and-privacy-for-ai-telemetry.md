---
title: Trace sampling, redaction, retention and privacy for AI telemetry
group: 17 · Latest AI systems design
order: 395
---
# Trace sampling, redaction, retention and privacy for AI telemetry

## Definition
Trace sampling, redaction and retention design decides which AI telemetry is kept, in what form, and for how long, balancing debuggability and eval value against storage cost and privacy/legal risk. Sampling selects a subset of traces (head-based at request start, tail-based after outcome known). Redaction removes or masks sensitive content — PII, secrets, regulated data — from prompts, tool arguments and outputs before storage. Retention tiers data by sensitivity and usefulness over time.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| raw traces         | --> | sample + redact    | --> | retained telemetry |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- privacy deletion ----+
```

## Intuition
AI traces are unusually dangerous telemetry: they contain the actual content users typed, documents retrieved, and actions taken. Keeping everything forever maximises both debugging power and breach impact. The design goal is to keep the maximum signal per unit of risk: rich metadata for all requests, full payloads for a sampled, redacted, access-controlled subset, and short fuses on anything sensitive.

## How it works / Formal theory
Sampling strategies: head sampling (decide at start, e.g. 5% of requests) is simple and unbiased but wastes budget on boring successes; tail sampling buffers spans and keeps traces matching policies — errors, slow, expensive, low judge score, safety-flagged — plus a small uniform baseline for unbiased estimation. Stratified sampling oversamples rare high-value segments (new model version, enterprise tenant, non-English) with sampling weights recorded for reweighting.

Redaction pipeline: pattern-based detectors (emails, phone, card numbers, API keys), NER models for names/addresses, allowlist-based field handling for tool arguments (store hashes or ids, not raw values), and format-preserving masking where structure matters for debugging. Redaction must run before persistence, ideally in the collector/SDK, and its own failure mode must be fail-closed for regulated data. Measure redactor precision/recall on labelled samples; a redactor that misses 2% of card numbers is a compliance incident waiting for volume.

Retention tiers (illustrative): aggregated metrics 13+ months; span metadata (versions, tokens, latency, status) 90 days; redacted payloads 14–30 days; raw payloads, where legally permitted at all, hours–days in a restricted store. Deletion must propagate to derived datasets (eval sets mined from traces) and backups per policy; user deletion requests (GDPR/CCPA-style) require trace lookup by subject id, which itself must be stored as a pseudonymous key.

Access control: role-based access to payload stores, audit logging of trace views, break-glass process for incident debugging, and tenant isolation in multi-tenant systems.

```
keep_probability(trace) = base_rate
  raised to 1.0 if error / safety_flag / cost > threshold / latency > SLO
  payload stored only after redaction; raw payload TTL << metadata TTL
```

## Worked example
Hypothetical: an agent platform handling 2M tasks/day. Full traces average 60KB with payloads → 120GB/day raw. Policy: metadata for 100% (4KB/trace, 90 days ≈ 720GB), tail-sampled payloads: all errors/safety flags (~1.5%) plus 2% baseline ≈ 70k traces/day, redacted, 21-day retention ≈ 88GB. Redaction catches emails/cards/keys by pattern plus NER for names; quarterly audit on 2,000 sampled payloads finds residual PII in 0.3% of traces, mostly free-text addresses — a second-pass model is added for address-like spans. A user deletion request is executed via pseudonymous subject key across trace store and two derived eval datasets within the policy window, with the deletion itself audit-logged. Debugging capability is preserved: any incident class has full exemplars, and unbiased quality estimation uses the weighted baseline sample.

## Comparisons & trade-offs
| Strategy | Signal kept | Cost | Privacy risk | Bias |
|---|---|---|---|---|
| Keep everything | Maximum | Highest | Highest | None |
| Head sampling 1–5% | Uniform subset | Low | Medium | Low |
| Tail sampling | Failures/outliers rich | Medium | Medium | High (by design) |
| Metadata only | Versions/tokens/latency | Lowest | Low | None |
| Redacted payloads | Content minus PII | Medium | Low–medium | Redactor blind spots |

## Failure modes & traps
- Sampling decisions that discard exactly the rare failure class later under investigation, with no baseline.
- Redaction applied at query time instead of ingest, leaving raw PII in storage and backups.
- Secrets in tool arguments (tokens, connection strings) persisted in traces and visible to all engineers.
- Derived eval datasets exempted from retention/deletion, becoming a permanent PII copy.
- Sampling weights not recorded, so quality estimates from tail-sampled traces are wildly pessimistic.
- Trace access unaudited; insider browsing of user conversations undetectable.

## Interview follow-ups
**Q: Head vs tail sampling?** A: Tail for incident/eval value (keep errors, slow, expensive, low-score), plus a small head-sampled baseline for unbiased rates; record weights.
**Q: Where does redaction run?** A: Before persistence, in SDK/collector, fail-closed for regulated classes; audited for residual PII.
**Q: Retention design?** A: Tier by sensitivity: metrics longest, metadata medium, redacted payloads short, raw payloads shortest or never.
**Q: User asks for deletion?** A: Pseudonymous subject key enables lookup across traces and derived datasets; propagate to backups per policy; audit the deletion.
**Q: Debugging needs raw content — now what?** A: Break-glass access with approval, time-boxed, audit-logged; or reproduce from redacted payload plus structure-preserving masks.

## Deep dive — derivations, edge cases and decision rules

### Pricing the kept trace

Sampling policy can be derived from two quantities: how much storage a kept trace consumes, and how much estimation error a discarded trace creates. With stratified or tail sampling, each retained trace carries inclusion probability $\pi_i$, and unbiased rate estimates use inverse-probability weights $w_i=1/\pi_i$. The variance penalty is governed by the spread of weights: a policy keeping all errors ($\pi=1$) plus 0.5% of successes ($\pi=0.005$, weight 200) estimates success-side quantities from a thin, heavily weighted sample, so confidence intervals widen even though the retained set looks large. Tail sampling also needs buffer memory before the keep decision, roughly

$$
M_{\text{buffer}}\approx \lambda_{\text{spans}}\times \bar s_{\text{span}}\times T_{\text{decision}},
$$

where $T_{\text{decision}}$ is how long spans wait for the trace outcome. Long agent runs stretch this window, so buffering cost grows with task duration, not just throughput.

Take a hypothetical children's homework tutor handling 6 million sessions per month, about 200,000 daily, with stricter privacy expectations than a general chatbot. Metadata averages 3 KB per session; full redacted payloads average 45 KB. Keeping metadata for all sessions for 90 days needs roughly $200{,}000\times3\text{ KB}\times90\approx54$ GB before replication. Keeping payloads for all sessions for 30 days needs about 270 GB, still not enormous, which shows storage alone rarely justifies retention; breach impact and deletion obligations do. A policy keeping payloads for all safety flags (0.4%), all errors (1.1%) and a 1% baseline retains about 2.5% of sessions, near 5,000 payloads daily and 6.8 GB over 30 days. Sensitivity: if a product change doubles session length, payload retention doubles while metadata is flat, and if the baseline sample rises to 5% for a quality study, retained payloads roughly triple, so study sampling needs its own expiry.

Redaction quality has a volume derivation too. If 8% of sessions contain a name or school identifier, the redactor misses 1.5% of those, and 5,000 payloads are retained daily, expected residual exposures are $5{,}000\times0.08\times0.015=6$ sessions per day entering storage with identifiers intact. Halving the miss rate matters more than shaving retention from 30 to 21 days, because exposure count scales with miss rate and retained volume, while retention only scales dwell time.

Edge cases include secrets pasted into tool arguments, images whose text bypasses text redactors, retrieved documents containing third-party personal data, and embeddings that can partially invert source text. Deletion requests must reach derived eval sets, fine-tuning corpora and backups on their own clocks. Pseudonymous subject keys help deletion but become linkable identifiers themselves if shared across products.

Rules: if a data class is regulated or involves minors, then default to metadata-only with payload capture by explicit, time-boxed exception. If tail sampling keeps a class at $\pi=1$, then record weights anyway so rates remain estimable. If measured redactor recall on audited samples falls below the threshold implied by retained volume, then stop payload retention until recall recovers, rather than accepting a known daily exposure count. If a derived dataset cannot honour deletion, then it must not be built from payloads. If decision latency for tail sampling exceeds collector buffer capacity at peak span rate, then shorten traces, sample earlier, or accept head sampling for the longest workflows.

Retention interacts with model-improvement value in a way that is easy to misprice. Payloads kept for 30 days can only teach the team about failures discovered within that window, so slow-emerging classes, such as seasonal document formats, vanish before anyone mines them. Metadata and failure-class labels kept longer preserve the outline of those classes even after payloads expire. If a failure class is confirmed, then promote a small number of redacted exemplars into a governed eval set with its own retention basis, instead of extending blanket payload retention for everything.

### Sources
- [OpenTelemetry sampling concepts](https://opentelemetry.io/docs/concepts/sampling/)
- [OpenTelemetry Collector redaction processor](https://github.com/open-telemetry/opentelemetry-collector-contrib/tree/main/processor/redactionprocessor)

## Cheat sheet
- Metadata for all; payloads sampled, redacted, access-controlled, short-lived.
- Tail sampling keeps errors/outliers; keep a weighted uniform baseline for unbiased estimates.
- Redact before storage; measure redactor recall; fail closed on regulated data.
- Retention tiers by sensitivity; deletion propagates to derived datasets.
- Audit trace access; tenant isolation; pseudonymous subject keys.
