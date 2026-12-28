---
title: Multi-model and multi-provider gateway design
group: 15 · AI/ML system design
order: 298
---
# Multi-model and multi-provider gateway design

> 15.1 LLM inference serving · Priority P1

## Definition

An LLM gateway is the control plane between applications and models: one unified API fronting multiple models and providers (OpenAI, Anthropic, Google, self-hosted), handling routing, failover, rate limiting, cost accounting, caching, guardrails, and observability. It exists because model choice changes faster than application code should, providers fail and rate-limit independently, and every team reimplementing retries, metering, and fallback logic is waste and risk.

## Intuition

Treat models as interchangeable-ish backends behind a stable internal contract, the way load balancers treat servers — with the twist that backends differ in quality, price, latency, and behaviour, not just capacity. The gateway makes those differences explicit, measurable, and switchable by configuration, so a provider outage or price change is a config event, not an incident plus a rewrite.

## Diagram

```
[Apps] --> [LLM gateway: auth, quotas, logging] --> [Provider A]
                                                --> [Provider B]
                                                --> [Self-hosted models]
```

## How it works / Formal theory

Gateway responsibilities in request path order: authentication and tenant resolution; request normalisation to internal schema; policy checks (allowed models, data-residency constraints, PII rules); routing decision (task, cost, latency, quality tier, provider health); provider adapter translating to native API (message formats, tool-calling dialects, streaming event shapes); response normalisation; metering (tokens by model/tenant for chargeback); logging/tracing with prompt-redaction policy. Reliability mechanics: health-aware routing, circuit breakers per provider/model, retries only where safe (idempotent, pre-first-token), failover chains with quality-delta awareness, timeouts budgeted across attempts.

```
routing score = w_q x quality(task,model) - w_c x cost - w_l x latency_p95
  subject to: residency, context length, tool support, tenant policy
failover: primary error/timeout before first token -> secondary; mid-stream
  failure -> partial + error (cannot transparently restart generation)
eval gate: routing config change -> offline eval suite -> shadow -> canary %
```

Configuration is versioned and deployed like code; every response records model, provider, route reason, and config version for reproducibility. Cost accounting reconciles gateway metering against provider invoices. Data governance: prompts routed only to providers meeting residency/retention terms per tenant; zero-retention endpoints where required; regional pinning.

## Worked example

Hypothetical: company with 40 product teams calling models directly, three provider contracts, no visibility into spend. Gateway rollout: unified OpenAI-compatible internal API, adapters for three providers plus self-hosted vLLM fleet. Routing policy: extraction/classification to small self-hosted model, general chat to mid provider model, hard reasoning to frontier model A with frontier model B as failover. Incident drill: provider A returns 5xx for 20 minutes; circuit breaker opens after error threshold, traffic shifts to B within seconds, quality delta pre-measured by eval suite (acceptable for chat tier), cost delta logged. Hypothetical outcomes after a quarter: spend visibility per team, 35% cost reduction from routing and caching, zero application changes during two model migrations. Failure mode rehearsed: gateway itself must not become SPOF — stateless replicas across zones, config cached locally, bypass mode documented.

## Comparisons & trade-offs

| Approach | Flexibility | Ops burden | Risk | Fits |
| --- | --- | --- | --- | --- |
| Direct provider SDKs | Low | Low initially | Lock-in, duplicated logic | Prototype |
| Open-source gateway (LiteLLM etc.) | High | Medium | Feature gaps, scaling | Most teams |
| Commercial gateway | High | Low | Cost, data path trust | Regulated, fast start |
| Build custom gateway | Total | High | Reinvention | Scale, special policy |
| Provider-native router only | Medium | Low | Single-provider lock-in | Committed single provider |

## Failure modes & traps

- **Gateway as SPOF/bottleneck**: every token flows through it; stateless horizontal scaling, connection pooling, streaming pass-through without buffering.
- **Silent quality change on failover**: backup model behaves differently (format, refusals, tool syntax); eval-gated fallback pairs and response validation.
- **Retry storms** multiplying provider load during outages; bounded retries with jitter, only pre-first-token.
- **Adapter drift**: provider API changes break translation layers; contract tests per adapter, versioned pins.
- **Metering gaps**: streamed/cancelled requests miscounted, chargeback disputes; reconcile with provider usage APIs.
- **Policy bypass**: teams calling providers directly around the gateway; network egress controls and key custody enforce the path.
- Logging full prompts by default creating a PII honeypot; redaction and retention policy from day one.

## Interview follow-ups

**Q: Failover mid-stream — possible?** A: Not transparently; options are error with partial, or restart generation on secondary discarding partial (cost/latency, possible inconsistency). Prefer pre-first-token failover, fast TTFT health signals.
**Q: How do routing changes ship safely?** A: Offline evals per task, shadow traffic comparison, canary percentage with quality/cost/latency dashboards, instant config rollback.
**Q: Unified API vs provider-native features?** A: Common denominator for portability, explicit escape hatches for provider-specific features flagged as lock-in in code review.
**Q: Cost attribution design?** A: Tenant/team tags on every request, token metering by model, daily reconciliation vs invoices, budgets with alerts and hard caps.
**Q: Data residency enforcement?** A: Tenant policy filters eligible providers/regions before routing scoring; audit log proves where each request went.

## Operational notes

Gateway analytics close the loop: per-team spend, model mix, failover frequency, latency and error rates by provider, and cache hit rates should be visible to both platform and product teams. That visibility is often the gateway's fastest payback, surfacing duplicated workloads, runaway jobs, and models that can be downgraded. Review provider concentration quarterly; a gateway that technically supports failover but routes ninety-nine percent to one provider has concentration risk that only drills can retire.

## Deep dive — derivations, edge cases and decision rules

Gateway reliability arithmetic is unforgiving: if the gateway adds a serial dependency with availability $A_g$ in front of providers with availability $A_p$, end-to-end availability is bounded by $A_g$ no matter how good failover is, because every request traverses the gateway. Failover improves the provider term — two independent providers at 99.9% each give a combined 99.9999% if failures are truly independent — but shared fate (same region, same underlying model host, same DNS or identity dependency) makes independence the questionable assumption. Latency adds similarly: gateway processing, adapter translation, and an extra network hop add fixed milliseconds, while retries multiply tail latency, since a request that fails over pays the first attempt's timeout plus the second attempt's full latency. Timeout budgeting therefore derives from the SLO: if p99 budget is $T$ and failover must fit inside it, first-attempt timeout cannot exceed roughly $T$ minus second-attempt p95, which forces aggressive timeouts that themselves cause false failovers under load:

$$A_{\mathrm{total}} = A_g \cdot \left(1 - \prod_i (1-A_i)\right), \qquad T_{\mathrm{attempt1}} + T_{\mathrm{attempt2}} \le T_{\mathrm{SLO}}$$

Cost routing has a parallel derivation: expected cost per successful task, not per request, is the honest metric, because a cheap model that fails and retries on an expensive one can cost more than starting expensive. Dividing route cost by task success probability exposes routes that look cheap per token and expensive per outcome.

Second quantified example (hypothetical): a platform team routes 2.5M requests/day across two providers and a self-hosted fleet. Primary provider hypothetical availability 99.85%, secondary 99.9%, gateway tier 99.95% across zones. Combined provider term is about $1 - 0.0015 \times 0.001 = 99.99985\%$, but multiplied by gateway availability the ceiling is about 99.9499% — the gateway, not providers, owns the error budget, arguing for investment in gateway simplicity over a third provider. Latency: SLO p99 TTFT 2.5 s; primary p95 TTFT 900 ms, so first-attempt timeout is set at 1.4 s to leave room for failover, accepting that slow-but-alive primary responses beyond 1.4 s are abandoned and paid for twice. Sensitivity check: if gateway availability halves its error rate to 99.975% through stateless multi-zone deployment, total availability rises to about 99.9749%, a bigger gain than any provider change. If traffic doubles, gateway connection pooling and streaming pass-through throughput, not routing logic, become the scaling limit, and per-request logging of full prompts turns into a storage and privacy liability at twice the rate.

Edge cases beyond the usual list: provider rate limits are per-account, so failover during a quota exhaustion event shifts load to a secondary whose quota was sized for spillover, not full traffic, cascading the outage. Streaming responses defeat standard retry logic once tokens have flowed, and clients may have rendered partial output that a restart contradicts. Model version pinning differs by provider — some silently update aliases — so identical gateway config can change behaviour underneath eval baselines. Token counting differs across tokenisers, making cross-provider cost comparison and context-limit checks approximate in ways that surface as truncated prompts. Finally, guardrail and PII-scanning stages inside the gateway see every prompt, concentrating sensitive data in one system's logs and memory, a security posture that must be designed rather than inherited.

Decision rules: if gateway availability is below provider availability, then simplify and replicate the gateway before adding providers, because serial dependencies cap the total. If failover pairs have not been eval-compared, then treat failover as degraded mode with user-visible signalling, because silent quality change erodes trust. If a route's cost per successful task exceeds the direct expensive route, then remove it despite cheap tokens, because retries erase the saving. If data-residency or retention terms differ by tenant, then filter eligible providers before scoring cost or latency, because policy is a constraint, not a preference. If teams can bypass the gateway with direct keys, then fix key custody and egress first, because metering and policy only work on traffic that actually flows through.

### Sources

- [LiteLLM documentation](https://docs.litellm.ai/docs/)
- [Envoy Proxy documentation: What is Envoy](https://www.envoyproxy.io/docs/envoy/latest/intro/what_is_envoy)

## Cheat sheet

- One internal API, adapters per provider, routing by quality/cost/latency/policy.
- Circuit breakers, pre-first-token failover, bounded retries; mid-stream failure is explicit.
- Eval-gated routing changes: offline suite → shadow → canary → full.
- Meter tokens per tenant/model; reconcile with provider invoices.
- Gateway stateless and multi-zone; prompt logging redacted by policy.
- Record model/provider/route/config version on every response.
