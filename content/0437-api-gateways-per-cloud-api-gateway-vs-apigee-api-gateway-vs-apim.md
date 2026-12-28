---
title: API gateways per cloud: API Gateway vs Apigee/API Gateway vs APIM
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 437
---
# API gateways per cloud: API Gateway vs Apigee/API Gateway vs APIM

> 18.2 Landing zones, identity & networking · Priority P1

## Definition

API gateways are the managed front door for APIs: routing, authentication, rate limiting, quotas, request transformation, versioning and analytics. AWS API Gateway, GCP Apigee (and the lighter API Gateway), and Azure API Management (APIM) differ in depth: Apigee and APIM are full API-management platforms with developer portals and productisation; AWS API Gateway is a leaner request router tightly bound to Lambda and AWS services.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  API Gateway vs Apigee/API Gateway vs  |
           |                  APIM                  |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

A gateway earns its place when many consumers, partners or products share APIs and need keys, quotas, plans and observability in one place. For a single internal service behind a load balancer, a gateway can be pure overhead — latency, cost per request, and another config surface.

## How it works

Common capabilities: API keys and OAuth2/JWT validation, per-client rate limits and quotas, request/response transformation, caching, versioning (path/header), mocking, developer portal with onboarding and analytics. Placement options: public edge, private/internal (VPC/VNet-attached), and hybrid/self-hosted data plane (Apigee hybrid, APIM self-hosted gateway, AWS patterns with ALB + authorizers).

- **AWS API Gateway**: REST APIs (rich features: usage plans, API keys, request validation, caching, WAF) vs HTTP APIs (cheaper, lower latency, JWT authorizers, fewer features) vs WebSocket APIs. Lambda authorizers for custom auth; resource policies for private APIs via VPC endpoints. Throttling at account/stage/method levels; 29-second integration timeout is a hard design constraint.
- **Apigee**: proxy bundles with policies (SpikeArrest, Quota, OAuth, mediation, threat protection), environments, API products and developer apps; analytics and monetisation built in. GCP API Gateway is the lightweight OpenAPI-driven option fronting Cloud Run/functions.
- **Azure APIM**: tiers from Consumption (serverless, per-call) to Premium (VNet injection, multi-region gateways, self-hosted gateway for hybrid/on-prem). Policy XML for transformation/auth/rate-limit; developer portal; workspaces for federated API teams.

Auth design: validate JWTs at the gateway (issuer, audience, scopes), pass identity context to backends over mTLS or signed headers, and never trust client-supplied identity headers that bypass the gateway — backends must reject direct traffic (private networking, security groups, or gateway-signed tokens).

```
gateway_cost ≈ requests × per_request_fee + data_processed   (at 1B req/month, per-request fees dominate — compare with ALB/Envoy self-hosted)
added_latency ≈ 1–10 ms typical (hypothetical), more with transformation/authorizer calls
```

Governance scales with the catalogue: API design standards (naming, errors, pagination, idempotency keys) enforced by linting OpenAPI specs in CI, gateway policies templated per environment, and lifecycle states (preview, GA, deprecated, retired) visible in the portal with consumer notifications. Analytics per consumer — latency, error rate, quota headroom — turn support conversations from anecdotes into data, and identify the partners who need migration help before a version sunset becomes an incident.

## Worked example

Hypothetical partner API: 200 partners, tiered quotas (free 10k/day, paid 1M/day), OAuth2 client credentials, versioned v1/v2, SLA 99.9%. Gateway provides API products per tier, quota counters, spike arrest per partner, JWT validation, request logging to analytics, and a developer portal for self-service keys. Backend services stay private; gateway is the only ingress. Cost check: 300M requests/month at API-Gateway-REST-like pricing (~$3.50/million) ≈ $1,050/month plus caching — acceptable against partner revenue, but the same traffic internal-only would justify HTTP APIs or plain ALB at a fraction. The gateway decision is a product decision, not just a routing one.

## Comparisons & trade-offs

| Dimension | AWS API Gateway | Apigee / GCP API Gateway | Azure APIM |
|---|---|---|---|
| Positioning | Lean router + usage plans | Full API management / lightweight | Full API management |
| Auth | IAM, Lambda/JWT authorizers, API keys | OAuth policies, API keys | OAuth/JWT policies, subscriptions |
| Private/hybrid | Private APIs via VPC endpoints | Apigee hybrid runtime | VNet injection, self-hosted gateway |
| Portal/products | Basic usage plans | Developer portal, products, monetisation | Developer portal, products, workspaces |
| Watch-out | 29 s timeout, REST vs HTTP feature split | Cost/complexity at small scale | Tier features (VNet only on higher tiers) |

## Failure modes & traps

Gateway as the only auth layer while backends remain publicly reachable; API keys treated as authentication for sensitive APIs; quota counters that are eventually consistent surprising burst behaviour; transformation policies becoming an untestable second codebase; versioning by forking whole APIs with no deprecation path; caching authenticated responses across users; per-request pricing shock at high internal volume.

## Interview follow-ups

**Q: Gateway vs service mesh vs plain LB?** A: Gateway for north-south consumer management; mesh for east-west identity/telemetry; LB when no per-consumer policy is needed.

**Q: Rate limiting fairness?** A: Token buckets per API key/client plus global spike arrest; return 429 with Retry-After; quotas for billing tiers, limits for protection — separate concepts.

**Q: Long-running operations?** A: Async pattern — 202 + status polling/webhooks; gateway timeouts make synchronous long calls fragile.

**Q: Multi-region APIs?** A: APIM multi-region gateways, Apigee multi-region, AWS regional APIs behind Route 53/CloudFront; quota counters and key replication are the hard part.

**Q: Versioning strategy?** A: URI version for breaking changes, additive evolution otherwise, sunset headers and usage analytics before retiring versions.

## Deep dive — derivations, edge cases and decision rules

### Token buckets, quotas, and what a 429 really costs

Most gateway throttles (API Gateway usage plans, Apigee SpikeArrest/Quota, APIM rate-limit policies) reduce to a token bucket: tokens refill at rate $r$, bucket depth $b$ absorbs bursts, and a request is admitted only when a token is available. Over any window $t$, admitted requests are bounded by

$$N(t) \le b + r t, \qquad T_{recover}=\frac{b_{spent}}{r}$$

so a client that spends its whole burst allowance must wait $b/r$ seconds to regain full burst capacity, regardless of how the vendor dashboard labels the limit. Quotas differ mechanically: a daily quota is a counter with a reset boundary, which invites boundary gaming — a client can fire $2Q$ requests across midnight while never violating either day's $Q$. The gateway's own overhead also compounds with authoriser design: a remote JWT introspection or Lambda authoriser call adds its latency serially to every request unless results are cached for the token lifetime, and cache TTL then becomes a revocation delay you have implicitly accepted.

### Second example: connected-device telemetry API

Suppose a hypothetical appliance fleet of $400{,}000$ devices each posts telemetry every $60$ seconds through APIM or Apigee, averaging $6{,}667$ requests per second, but firmware synchronises posts to the top of the minute, compressing arrivals into a $5$-second window: instantaneous rate becomes $80{,}000$ rps, twelve times the mean. A per-device bucket with $r=1/60$ per second and $b=3$ admits the burst pattern legitimately while capping a malfunctioning device at three rapid retries; the platform-level spike-arrest, however, must be sized for $80$k rps or the gateway itself rejects healthy traffic. Sensitivity: adding uniform jitter of $\pm30$ seconds to device timers flattens arrivals toward the $6.7$k mean, cutting required gateway headroom roughly tenfold without changing daily volume ($400{,}000 \times 1{,}440 \approx 576$ million requests/day). At a hypothetical USD 3.50 per million, that volume is about USD 2,016/day in per-request fees alone, which flips the decision toward a lightweight HTTP API, ALB-plus-authoriser, or direct MQTT ingestion; at one tenth the fleet size the same maths gives USD 202/day and full API management is easily justified.

### Failure modes worth rehearsing

Eventually consistent quota counters across gateway regions let a client exceed limits by spraying regions, so global quotas need either a single counting region or acceptance of $k$-fold overrun across $k$ regions. Transformation policies that rewrite payloads break request signing and idempotency-key hashing downstream. Cached authoriser decisions outlive credential revocation. Finally, gateway retries layered over client retries multiply load: three attempts at each of two layers is nine backend calls for one user action during an outage, precisely when backends can least afford them.

### Decision rules

- If sustained volume exceeds roughly $50$ million requests/day and consumers are internal, then price HTTP APIs or plain load balancing before buying management depth.
- If burst-to-mean ratio exceeds $5\times$, then fix client jitter or bucket depth first; buying gateway capacity for synchronised timers wastes money.
- If revocation must take effect within $60$ seconds, then cap authoriser cache TTL below that bound and accept the added latency.
- If a quota protects revenue rather than infrastructure, then use rolling windows instead of calendar resets to prevent boundary doubling.

Versioning economics deserve the same rigour. Running v1 and v2 side by side doubles gateway configuration, authoriser rules, and quota accounting, while consumers migrate at their own pace; usage analytics per version turn sunset from an argument into a date. If v1 still carries $8\%$ of traffic after two quarters, the remaining consumers are usually the least resourced partners, so migration help and a hard deadline with contractual notice work better than indefinite dual-running. Deprecation headers plus per-consumer dashboards make that conversation factual months before the deadline arrives.

### Sources

- [AWS API Gateway developer guide](https://docs.aws.amazon.com/apigateway/latest/developerguide/welcome.html)
- [Azure API Management key concepts](https://learn.microsoft.com/en-us/azure/api-management/api-management-key-concepts)

## Cheat sheet

- Apigee/APIM = API product platform; AWS API Gateway = lean router (REST vs HTTP APIs).
- Validate JWT at gateway; backends private and reject non-gateway traffic.
- Quotas (billing) ≠ rate limits (protection); both per consumer.
- Per-request pricing decides internal vs partner use; 29 s AWS integration cap.
- Portal, products and analytics are the reason to buy management depth.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
