---
title: REST vs GraphQL: over-fetching, N+1, caching
group: 2 · Fundamentals
order: 26
---
# REST vs GraphQL: over-fetching, N+1, caching

> 2.1 Networking & protocols · Priority P1

## Definition

REST exposes resources at URLs with server-defined response shapes. GraphQL exposes a typed schema and a single endpoint where clients declare exactly the fields and nested relationships they need, resolved field by field on the server. The trade is server-defined simplicity and HTTP cacheability against client-defined precision and aggregation across resources in one round trip.

## Intuition

Mobile and web clients evolving at different speeds suffer under REST: one screen needs data from five resources (five round trips, or a bespoke aggregate endpoint per screen), and each response carries fields most clients ignore (over-fetching) while missing fields others need (under-fetching). GraphQL lets each client ask for its exact shape. The bill arrives server-side: arbitrary client queries are hard to cache, easy to make expensive, and naive resolvers generate N+1 database queries.

## Diagram

```text
REST:    Client --> GET /users/1 --> fixed shape (over/under-fetch)
         Client --> GET /users/1/posts, /followers ... (many calls)
GraphQL: Client --one query, exact fields--> Gateway/resolvers
                                                  |
                                        DataLoader batches -> DB
         N+1 avoided by batching; caching moves to persisted queries
```

## How it works / Formal theory

GraphQL execution: parse and validate query against schema, then resolve fields; each field has a resolver function. The N+1 trap:

```text
query { posts(first: 20) { title author { name } } }
naive: 1 query for posts + 20 queries for authors = 21 DB queries
DataLoader: batch author IDs per tick -> 1 query; total 2
```

DataLoader-style batching plus per-request caching is mandatory infrastructure, not optimisation. Query cost control is the other: depth limits, complexity scoring (each field has cost, lists multiply), timeouts, and persisted queries (allow-listed query hashes) for public APIs. Without these, a client can craft `friends { friends { friends { ... } } }` and amplify one request into a database denial-of-service.

Caching asymmetry: REST GETs cache at CDN/browser by URL with ETags. GraphQL POSTs to one endpoint defeat HTTP caching; options are persisted queries over GET (cacheable by hash), response caching keyed by query+variables, or field-level caching in resolvers. Authorisation also moves: REST checks per endpoint; GraphQL must check per field/object, since one query traverses many resources — a classic data-leak source.

Over-fetching quantified (hypothetical): user object 2 KB JSON; mobile list needs 3 fields ≈ 120 B. At 50k QPS, REST-full-object egress = 100 MB/s; GraphQL-trimmed = 6 MB/s. But if a BFF (backend-for-frontend) already shapes REST responses per client, GraphQL's advantage shrinks to flexibility and schema tooling.

Versioning: GraphQL evolves by adding fields and deprecating old ones, no version numbers; REST versions URLs or media types. Schema governance (who may add fields, deprecation policy) becomes an organisational process.

## Worked example (hypothetical)

Hypothetical social app screens: profile screen needs user + 20 posts + follower count + mutual friends. REST: 4 calls (or a custom aggregate endpoint that only this screen uses, duplicated per platform). GraphQL: one query, one round trip (~60 ms mobile RTT saved × 3), exact fields. Server side: resolvers batch via DataLoader; posts and counts from cache; mutual-friends computed from adjacency service with a complexity cap. Persisted queries in production: clients ship query hashes, server executes only registered queries, responses CDN-cacheable for public profiles.

```text
mobile --1 GraphQL query--> gateway -> resolvers --DataLoader batch--> DB/cache
REST alternative: 4 sequential/parallel calls, 4x header+TLS-amortised overhead,
                  over-fetched payloads, per-screen aggregate endpoints
```

Where REST wins in the same company: public partner API (cacheable, rate-limitable per endpoint, simple), file upload/download, and webhook-style integrations.

## Comparisons & trade-offs

| Dimension | REST | GraphQL |
|---|---|---|
| Response shape | Server-defined | Client-defined |
| Round trips | Multiple or aggregate endpoints | One |
| Over/under-fetching | Common | Minimal |
| HTTP caching | Native (URL, ETag) | Hard; persisted queries help |
| Query cost risk | Bounded per endpoint | Arbitrary; needs complexity limits |
| Authorisation | Per endpoint | Per field/object |
| Versioning | URL/media-type versions | Additive schema evolution |

## Failure modes & traps

- **N+1 resolvers** without DataLoader batching: latency and DB load explode with list size.
- **Unbounded query complexity**: nested lists as a DoS vector; enforce depth/cost budgets.
- **Field-level authz gaps**: endpoint checked, nested object leaked.
- **GraphQL for everything**: file transfer, simple CRUD and public cacheable APIs are worse fits.
- **Schema sprawl**: every team adds fields, none deprecate; governance required.

## Interview follow-ups

**Q: How do you cache GraphQL?**
A: Persisted queries via GET for CDN caching, plus resolver-level and DataLoader per-request caches.

**Q: REST with BFF per client vs GraphQL?**
A: BFF shapes responses but multiplies endpoints; GraphQL generalises shaping into the schema — choose by client count and churn.

**Q: Rate limiting GraphQL?**
A: By query complexity cost, not request count; one query can cost 1000x another.

**Q: Mutations and idempotency?**
A: Same discipline as REST POST: idempotency keys on mutations with side effects.

**Q: When does GraphQL hurt mobile latency?**
A: Huge single response blocks rendering; consider defer/stream directives or split queries for critical fields.

## Deeper mechanics

Federation is GraphQL's scaling answer for large organisations: multiple services each own a subgraph of the schema, and a gateway composes them into one graph, planning queries across services. This mirrors microservice ownership but introduces distributed query planning, entity resolution across subgraphs, and partial-failure semantics — one subgraph down should degrade fields, not the whole response. The operational burden is real and should be weighed against a simpler monolithic GraphQL server in front of internal APIs. Security review also changes shape: introspection should be disabled or restricted in production, query depth and complexity limits enforced at the gateway, and persisted queries preferred for first-party clients. For REST, the analogous scaling pattern is an API gateway aggregating services with per-route policies. Either way, the interview-worthy point is that API style and service topology interact: the query language does not remove distributed-systems costs, it relocates them into resolvers, batching and gateway planning.

## Deep dive — derivations, edge cases and decision rules

### Cost is a tree, not a request

The formal difference between the styles is where query cost is bounded. A REST endpoint has a server-chosen cost: one request maps to a known set of queries, so rate limiting by request count is meaningful. A GraphQL query is a tree whose cost multiplies across list fields. If each field $i$ has unit cost $c_i$ and list fields multiply their subtree by expected length $n_i$, total cost is approximately

$$
\text{cost} \approx \sum_{\text{paths}} \prod_{\text{list fields on path}} n_i \times c_{\text{leaf}}
$$

so nesting three lists of length 50 yields up to $50^3 = 125{,}000$ leaf resolutions from one request. Complexity scoring, depth limits, and list-size caps exist to bound that product before execution. The N+1 problem is the same multiplication at the data layer: resolving a list of $n$ parents each fetching a child naively issues $1 + n$ queries, and with per-query latency $d$ executed serially the added latency approaches $n d$, while DataLoader batching collapses each level to one query per type, turning depth-$k$ nesting into roughly $k$ batched queries.

Over-fetching has a similarly concrete model. If a resource serialises to $S$ bytes but a client needs fraction $f$ of it, wasted egress per request is $(1-f)S$, and at request rate $q$ the waste is $q(1-f)S$ bytes per second, paid in bandwidth and mobile data plans. Under-fetching costs round trips instead: a screen needing $r$ resources pays up to $r$ sequential round trips if dependencies chain, or one round trip plus $r$ requests if parallel. GraphQL trades both for server-side resolution cost and the loss of URL-keyed HTTP caching, since one POST endpoint with arbitrary bodies has no cache key a CDN can use until persisted queries restore one.

### Second worked example (hypothetical): sensitivity to list size and clients

Hypothetical: a feed query returns 30 posts, each with author and 10 comments with their authors. Naive resolvers issue $1 + 30$ author queries plus $30$ comment queries plus up to $300$ comment-author queries — about 361 queries for one screen. At a hypothetical 2 ms per query with modest parallelism of 10, that is roughly 70 ms of database time and 361 round trips of load; DataLoader batching reduces it to about 4 queries (posts, post authors, comments, comment authors) and under 10 ms. Sensitivity to list size is the danger: raising posts from 30 to 100 more than triples naive query count to roughly 1,200 while batched count stays near 4, so unbatched cost scales with data and batched cost scales with schema depth. On the client side, if five platforms each need a different shape of the same screen, REST needs five aggregate endpoints or accepts over-fetching; GraphQL absorbs the variance in one schema but pushes authorisation to every field. The crossover is organisational: few stable clients favour REST plus a backend-for-frontend, many churning clients favour GraphQL.

### Edge cases and failure analysis

Field-level authorisation is the highest-severity GraphQL trap: an endpoint-level check passes, then a nested field traverses into another tenant's object, leaking data through a query that looked legitimate. Every resolver touching owned data must check the viewer, and tests must query across ownership boundaries. Persisted queries mitigate arbitrary-query abuse but create a deployment coupling: clients shipping a new query hash before the server registers it fail hard, so registration must lead client release. Error semantics differ too — GraphQL returns partial data with an errors array, so clients must handle a response that is simultaneously success and failure, and monitoring that only counts HTTP status will miss resolver failures entirely. Large single responses can also delay rendering, since one query waits for its slowest field where parallel REST calls let critical content paint first. REST's symmetric debt is versioned endpoints with subtly different shapes, plus round-trip latency for chatty mobile clients.

### Decision rules

- Choose GraphQL when many clients evolve independently and screens aggregate several resources; choose REST for public, cacheable, partner-facing, or file-transfer APIs.
- Treat DataLoader batching, complexity limits, depth caps, and list-size maxima as launch requirements, not optimisations to add after the first incident.
- Rate-limit GraphQL by computed query cost, not request count; a single nested query can outweigh thousands of simple ones.
- Enforce authorisation per field and per object, with cross-tenant query tests in CI.
- Use persisted queries for first-party production traffic to restore CDN caching and shrink the attack surface; disable or restrict introspection publicly.
- If a backend-for-frontend already shapes every response and client count is small, do not add GraphQL for fashion; the marginal gain is flexibility you may not need.

### Sources

- [GraphQL Specification, October 2021 edition](https://spec.graphql.org/October2021/)
- [RFC 9110: HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110)

## Cheat sheet

- GraphQL: client-shaped fields, one round trip; REST: server-shaped, cacheable.
- N+1 solved by DataLoader batching; complexity limits are mandatory.
- Authz per field in GraphQL; per endpoint in REST.
- Persisted queries restore caching and safety for public GraphQL.
- Public/simple/cacheable → REST; many evolving clients → GraphQL.
