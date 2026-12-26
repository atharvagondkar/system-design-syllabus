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

## Cheat sheet

- GraphQL: client-shaped fields, one round trip; REST: server-shaped, cacheable.
- N+1 solved by DataLoader batching; complexity limits are mandatory.
- Authz per field in GraphQL; per endpoint in REST.
- Persisted queries restore caching and safety for public GraphQL.
- Public/simple/cacheable → REST; many evolving clients → GraphQL.
