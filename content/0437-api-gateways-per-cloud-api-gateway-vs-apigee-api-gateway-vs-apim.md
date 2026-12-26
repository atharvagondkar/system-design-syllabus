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
