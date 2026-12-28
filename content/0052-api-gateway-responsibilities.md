---
title: API gateway responsibilities
group: 3 · Load balancing & traffic
order: 52
---

# API gateway responsibilities

## Definition

An API gateway is the managed entry point for external (and sometimes internal) API traffic: it terminates TLS, authenticates and authorises callers, enforces rate limits and quotas, routes to backend services, transforms requests/responses, and emits the logs, metrics, and traces that make API usage observable and billable. It is a reverse proxy specialised for APIs, sitting between clients and a fleet of services so cross-cutting policy lives in one enforced place instead of being reimplemented, inconsistently, in every service.

## Intuition

An airport terminal is the analogy: check-in and security (authentication), boarding-pass checks per gate (authorisation and quotas), departure boards and announcements (observability), and corridors to individual gates (routing). Airlines — the backend services — do not each run their own security line. But the terminal is also a chokepoint: if it is slow, under-provisioned, or its staff start making routing decisions that belong to airlines, everything suffers. Gateways succeed when they enforce policy and stay out of business logic.

## Diagram

```text
Clients --> API gateway --+--> AuthN/Z (keys, OAuth, mTLS)
                          +--> Rate limit / quota per client
                          +--> Routing, timeouts, retries
                          +--> Logging, metrics, tracing
                          v
                    Backend services (business logic only)
```

## How it works / Formal theory

Responsibilities divide into edge policy and traffic management. Authentication: API keys, OAuth2/OIDC token validation (signature, expiry, audience, scopes), mTLS for partners. Authorisation: scope/role checks per route, tenant identification. Traffic: per-client/per-tenant rate limiting and quotas, request size limits, timeouts, retries only where idempotent, circuit breaking toward sick backends, canary/weighted routing for new versions. Transformation: header injection (request ID, authenticated principal), protocol translation (REST to gRPC), response shaping for partner tiers. Observability: structured access logs with client identity, per-route latency/error metrics, trace context propagation — the data product and billing teams depend on.

Capacity and latency: the gateway is on every request path, so its overhead budget is small — a few milliseconds — and its throughput must exceed peak API traffic with headroom, typically by running it stateless and horizontally scaled behind a load balancer, with rate-limit state in a shared store or approximated locally. Token validation should be local (cached JWKS) rather than a call to an auth service per request, which would add a dependency and latency to every call. Configuration is code: routes, limits, and policies versioned and deployed with canary, because a bad gateway config is a total API outage.

Boundaries matter. Business logic, data aggregation across many services (beyond light composition), and domain authorisation that needs resource state belong in services or a BFF, not gateway plugins. Internal service-to-service traffic usually should not hairpin through the external gateway; a service mesh or direct calls with mTLS handle that plane. Managed offerings (AWS API Gateway, Apigee, Azure APIM, Kong, Envoy-based gateways) differ in where they run and how policy is expressed, but the responsibility set is stable.

```text
gateway_overhead_budget ≈ single-digit ms; must scale statelessly
per-request work: authN (local JWT verify) + authZ + limit check + route
quota state: shared store or local approximation with periodic sync
```

```text
Clients ─▶ API Gateway [TLS, auth, quotas, routing, logs] ─▶ Service A / B / C
                              └── per-client metrics ─▶ billing / abuse detection
```

## Worked example

Hypothetical: a public API serves 40,000 requests/s across 2,000 partner keys, with per-key limits from 10 to 5,000 requests/s. Before a gateway, each of 14 services implemented its own key check; two forgot rate limiting and one accepted expired tokens. Centralising at the gateway: JWT/API-key validation is local with cached keys, adding about 1–2 ms p99; rate limiting uses local token buckets synchronised to a shared counter every second, accurate within a few percent, avoiding a Redis round-trip per request that would add latency and a hard dependency. When one partner's leaked key is abused at 20,000 requests/s, the gateway sheds it at its 500/s quota and the backends never see the flood — the gateway's value is measured in incidents that do not reach services.

## Comparisons & trade-offs

| Concern | Gateway | Backend service | Mesh (internal) |
|---|---|---|---|
| Client authentication | Yes — keys, OAuth, mTLS | Trusts injected principal | Service identity (mTLS/SPIFFE) |
| Rate limits/quotas | Per client/tenant | Per-resource protection | Per-service circuit breaking |
| Routing/versioning | Path/host/header, canary | Owns its API contract | Traffic splitting, retries |
| Business logic | No | Yes | No |
| Observability | Access logs, usage metrics | Domain metrics/traces | Golden signals per hop |

## Failure modes & traps

- Putting business logic and multi-service aggregation into gateway plugins, creating an untestable distributed monolith at the edge.
- Calling an auth service on every request instead of validating tokens locally with cached JWKS.
- One shared rate-limit bucket for all clients, so one abusive tenant starves everyone; limits must be per identity.
- Gateway as single point of failure: one AZ, no headroom, config deploys without canary.
- Hairpinning internal traffic through the external gateway, adding latency and coupling internal availability to the edge tier.

## Interview follow-ups

**Q: Gateway vs load balancer — what is the difference?**

A load balancer spreads traffic across backends; a gateway adds API policy: authentication, quotas, transformation, usage analytics. Gateways usually sit behind or include L7 balancing.

**Q: Where does authorisation belong?**

Coarse checks (valid token, scope for route, tenant) at the gateway; resource-level decisions needing domain state in the service. The gateway injects a verified principal the service trusts.

**Q: How do you rate-limit at gateway scale without a bottleneck?**

Local token buckets per gateway instance with periodic synchronisation, accepting small inaccuracy, or sharded shared counters. Exact global limits cost a round-trip per request.

**Q: Managed gateway or self-hosted Envoy/Kong?**

Managed for speed and compliance features; self-hosted for latency, cost at very high throughput, or unusual policy. Either way, config as code and canary deploys are non-negotiable.

**Q: What belongs in a BFF instead of the gateway?**

Client-specific aggregation and shaping for web/mobile. The gateway stays policy-focused; the BFF is a service owned by the client team.

## Deep dive — derivations, edge cases and decision rules

### Mechanism and capacity derivation

A gateway's capacity is the sum of small per-request costs multiplied by peak rate, so derive it bottom-up. Let each request consume $c_{\text{tls}}$ amortised TLS cost (handshakes divided by requests per connection), $c_{\text{auth}}$ for token or key verification, $c_{\text{limit}}$ for the quota check, $c_{\text{route}}$ for matching and proxying, and $c_{\text{log}}$ for emitting access logs and metrics, all in CPU-seconds. At peak rate $R$ requests/s and target utilisation $u$ per core, the cores required are

$$
N_{\text{cores}} = \frac{R \times (c_{\text{tls}} + c_{\text{auth}} + c_{\text{limit}} + c_{\text{route}} + c_{\text{log}})}{u}.
$$

The terms differ wildly in character. Symmetric TLS record processing is cheap per byte; a full handshake with certificate signing is not, so connection reuse (keep-alive, HTTP/2 multiplexing) is a capacity feature, not a nicety. Verifying an RS256 JWT signature is a public-key operation costing tens of microseconds to a few hundred. The quota check is the dangerous term: a local token bucket costs nanoseconds, but a remote counter adds a network round trip whose *latency* matters more than its CPU, and whose failure mode must be chosen in advance. Concurrency, not just rate, sizes memory and file descriptors: by Little's law, in-flight requests equal $R \times$ mean gateway residence time, so a backend that slows from 50 ms to 2 s multiplies gateway connection and buffer occupancy forty-fold at constant $R$ — gateways must enforce backend timeouts and connection caps or they become the queue that hides the outage.

Availability compounds multiplicatively. If the gateway tier is 99.95% available and sits in series with everything, no API behind it can exceed that figure, which is why gateway deploys, config pushes, and certificate rotations are availability events requiring canaries and instant rollback, and why headroom must survive losing one availability zone: with $n$ equal zones, provisioned capacity must exceed peak by a factor of at least $n/(n-1)$ before any growth margin.

### Second worked example (hypothetical sensitivity analysis)

Hypothetical: peak traffic is $R = 80{,}000$ requests/s. Measured costs are $c_{\text{auth}} = 0.25$ ms for JWT verification, $c_{\text{route}} + c_{\text{log}} = 0.35$ ms, amortised TLS $0.1$ ms, and a local limiter at $0.02$ ms, totalling about $0.72$ ms of CPU per request. That is $80{,}000 \times 0.00072 \approx 58$ CPU-seconds per second; at $u = 0.6$ to preserve latency headroom, roughly 96 cores, before AZ-loss margin. Sensitivity: if clients stop reusing connections and every request arrives on a fresh TLS handshake costing, say, 1.5 ms of signing and key exchange, $c_{\text{tls}}$ dominates and core count roughly triples — a client-behaviour change becomes a gateway capacity incident. If instead auth is delegated to a remote introspection call adding 3 ms of latency (not CPU), p99 gateway overhead blows its budget and in-flight concurrency rises by $80{,}000 \times 0.003 = 240$ extra held requests, plus a new serial dependency. The cheapest capacity lever is usually connection reuse and local verification, not bigger instances.

### Edge cases and failure analysis

Long-lived connections break the stateless-request assumption: WebSockets and server-sent events pin clients to instances, so deploys drain slowly and per-instance connection counts, not request rate, become the scaling signal. Large request bodies and slow clients (slowloris-style) hold buffers; enforce header/body timeouts and size caps at the gateway before backends see them. JWKS rotation is a classic self-inflicted outage: if the identity provider rotates signing keys and the gateway caches the old set too aggressively, every token fails validation simultaneously — cache with a short TTL, refresh on unknown `kid`, and alert on validation-failure rate. Clock skew between gateway and issuer turns `exp` checks into intermittent 401s; allow a small, explicit leeway. Retries configured at the gateway multiply with client retries, so gateway retry policy should generally be off for non-idempotent methods and budgeted elsewhere.

### Decision rules and thresholds

- Keep gateway-added p99 latency under roughly 10% of the API's latency budget; measure it as its own histogram, not inferred from backend timing.
- Verify tokens locally with cached keys; treat any per-request remote auth call as a design smell requiring justification.
- Provision for peak $\times\, n/(n-1)$ across zones at utilisation near 60%, and load-test with realistic connection reuse, not one connection per request.
- Rate limits and quotas are per identity from day one; a global bucket is an abuse amplifier, not a safeguard.
- Config changes canary like code, with automatic rollback on 5xx or auth-failure spikes.

### Sources

- [Amazon API Gateway Developer Guide](https://docs.aws.amazon.com/apigateway/latest/developerguide/welcome.html)
- [RFC 6749: The OAuth 2.0 Authorization Framework](https://www.rfc-editor.org/rfc/rfc6749.html)

## Cheat sheet

- Gateway = TLS, authN/Z, quotas, routing, transformation, usage observability.
- Stateless and horizontally scaled; overhead budget is single-digit ms.
- Validate tokens locally (cached JWKS); never per-request auth calls.
- Per-identity limits; config as code with canary deploys.
- Keep business logic in services; internal traffic uses mesh/direct calls.
