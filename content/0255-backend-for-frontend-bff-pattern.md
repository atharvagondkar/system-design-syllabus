---
title: Backend-for-frontend (BFF) pattern
group: 13 · Architecture patterns
order: 255
---
# Backend-for-frontend (BFF) pattern

## Definition
Backend-for-frontend (BFF) is a pattern where each client type — web, iOS, Android, partner API — gets its own backend service that aggregates, shapes, and tailors data from downstream microservices for that client's exact needs. Instead of one general-purpose API forcing every client to over-fetch, under-fetch (chatty N+1 calls), or embed aggregation logic, the BFF owns presentation-oriented composition: one call from the mobile app returns the home screen's data, trimmed for bandwidth and versioned with the app's release cadence. It is an API gateway's more opinionated sibling: gateways route and police; BFFs compose and adapt.

## Intuition
Mobile clients on metered networks, web clients with rich interactions, and TVs with limited input do not want the same payload. A single API serving all of them becomes a compromise everyone resents, or clients compensate with dozens of calls and client-side joins. The BFF moves composition server-side, per client, owned by the team that owns that client experience — Conway's law applied deliberately.

## Diagram

```
[Web app] --> [Web BFF] --+--> [Domain services]
[Mobile]  --> [Mobile BFF]-+    BFF composes; domain rules stay downstream
```

## How it works / Formal theory
**Responsibilities.** Aggregation/fan-out to downstream services (parallel calls with deadlines, partial-failure degradation: home screen renders without recommendations if that service is down), response shaping (field selection, flattening, precomputed display strings where appropriate), client-specific auth/session handling (cookie sessions for web, token handling for mobile), request coalescing/caching per client shape, and API versioning aligned to client release trains — mobile BFF versions live as long as old app versions in the wild. BFFs should contain presentation/composition logic, not core business rules; domain invariants stay in domain services, or every BFF reimplements pricing differently.

**GraphQL as BFF technology.** A GraphQL gateway per client (or one schema with client-specific persisted queries) lets clients declare exact fields, solving over/under-fetching without bespoke endpoints per screen; costs are query-cost control, caching complexity, and N+1 resolver pitfalls (DataLoader batching). REST BFFs with screen-shaped endpoints are simpler to cache and reason about, at the price of endpoint proliferation. Either way, downstream calls need timeouts, bulkheads, and circuit breakers — a BFF fanning out to 12 services multiplies tail latency (p99 ≈ max of 12 draws) unless deadlines and partial results are designed in.

**Ownership and scaling.** The client team owns its BFF, deploying on its cadence; platform team provides shared libraries (auth, observability, resilience). BFFs are stateless and horizontally scalable; cache aggressively at CDN/edge for anonymous/web content, per-user shaping limits cacheability. Watch duplication: three BFFs implementing the same composition drift — extract shared composition into a domain service or shared library when the third copy appears.

## Worked example
Hypothetical: a retail mobile app home screen needs user summary, cart count, recommendations, offers, and order status — five downstream services. Direct client calls: 5 round trips on a 150 ms RTT mobile network, sequential dependencies pushing time-to-content past 1.2 s, plus payload bloat from general-purpose APIs (180 KB). With a mobile BFF: one request, parallel fan-out server-side (p95 downstream 90 ms), shaped payload 35 KB, partial degradation if recommendations fail. Modelled time-to-content ≈ 150 ms RTT + ~120 ms server composition ≈ 270 ms. Versioning: BFF v3 serves app versions 7.x still used by 18% of users, letting the domain services evolve without breaking them. Numbers illustrative; the mechanism — fewer round trips, shaped payloads, client-aligned versioning — is the design.

## Comparisons & trade-offs
| Approach | Client calls | Payload fit | Versioning | Cost |
|---|---|---|---|---|
| Direct microservice APIs | Many, chatty | Over/under-fetch | Coupled to services | Client complexity, RTT pain |
| Single general API/gateway | Few | Compromise for all clients | One cadence for all | Lowest ops; client friction |
| BFF per client (REST) | One per screen | Tailored | Per-client cadence | N BFFs to own; duplication risk |
| GraphQL gateway | One, field-precise | Client-declared | Schema evolution | Query cost/caching complexity |
| BFF + GraphQL per client | One | Tailored + flexible | Per-client | Highest capability and complexity |

## Failure modes & traps
- **Business logic migrating into BFFs**, duplicated per client with divergent rules.
- **BFF as dumb proxy** adding a hop without composition/shaping value.
- **Serial fan-out** to downstream services, multiplying latency instead of parallel calls with deadlines.
- **No partial-failure design**: one downstream down blanks the whole screen.
- **Ignoring old app versions**: BFF changes breaking clients that cannot force-upgrade.
- **Duplication drift** across BFFs with no shared library/domain extraction trigger.

## Interview follow-ups
**Q: BFF or API gateway?** A: Gateway routes, authenticates, rate-limits generically. BFF composes and shapes per client. Many estates run gateway in front of BFFs; the roles are complementary, not alternatives.

**Q: GraphQL or REST BFF?** A: GraphQL when clients need flexible field selection across many screens and the team can handle query-cost/caching discipline. REST screen endpoints when caching simplicity and predictable payloads matter more.

**Q: What logic belongs in the BFF?** A: Composition, shaping, client-specific auth/session, degradation policy. Domain rules and invariants stay in domain services — BFFs must never become parallel implementations of pricing or eligibility.

**Q: How do you handle tail latency in fan-out?** A: Parallel calls, per-dependency deadlines, hedged/partial results, caching of slow-changing fragments, and bulkheads so one slow dependency cannot exhaust BFF threads.

**Q: When is a BFF overkill?** A: One client type, simple CRUD, small team — a well-designed single API suffices. BFFs pay when client needs genuinely diverge.

## Cheat sheet
- One backend per client type: aggregate, shape, degrade partially, version with the client.
- Parallel fan-out with deadlines; p99 is the max of downstream draws — design partial results.
- Presentation logic in BFF, domain invariants in domain services.
- GraphQL for field-precise fetching (DataLoader, query-cost limits); REST for cacheable screen payloads.
- Client team owns its BFF; extract shared composition at the third copy.
