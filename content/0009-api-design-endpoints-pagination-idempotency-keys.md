---
title: API design: endpoints, pagination, idempotency keys
group: 1 · Interview method & communication
order: 9
---
# API design: endpoints, pagination, idempotency keys

> 1.2 Estimation & API design · Priority P0

## Definition

API design is the contract between clients and system: resources and endpoints, request/response shapes, status and error semantics, pagination, versioning, and safety under retries. Two properties carry most weight in interviews: **pagination** that stays correct and cheap as data grows, and **idempotency** — the guarantee that repeating a request has the same effect as issuing it once, essential because networks force retries.

## Intuition

The API reveals the data model. Endpoints named around resources (`POST /posts`, `GET /users/{id}/timeline`) with cursor pagination imply a keyed store and stable ordering; offset pagination over a mutating feed implies duplicates and skipped items. Idempotency keys reveal whether you have thought about the moment a client times out after the server committed — the exact moment double-charges and duplicate posts are born.

## Diagram

```text
Client --POST /orders (Idempotency-Key: k)--> API gateway
                                                  |
                                                  v
                                      +-----------+-----------+
                                      | Validate + auth       |
                                      | Dedupe on key k       |
                                      | Cursor page: limit+1  |
                                      +-----------+-----------+
                                                  |
                                                  v
                                          Service --> DB
Response: status + error code + next_cursor (opaque)
```

## How it works / Formal theory

Resource modelling basics: nouns for resources, HTTP verbs for actions, status codes with meaning (201 created, 409 conflict, 422 validation, 429 rate-limited with `Retry-After`). Keep responses minimal and explicit about ordering.

Pagination options:

```text
Offset:  GET /feed?offset=10000&limit=20
  cost: DB scans/discards 10,000 rows; page drift when inserts occur
Cursor:  GET /feed?cursor=<opaque: last_seen_id+ts>&limit=20
  cost: index seek to cursor, O(limit); stable under inserts
  query: WHERE (created_at, id) < (?, ?) ORDER BY created_at DESC, id DESC LIMIT 21
```

Fetch `limit+1` rows to know whether a next page exists without a COUNT query. Cursors should be opaque (encoded, optionally signed) so clients cannot forge positions or depend on internals. Cursor pagination cannot jump to page 437 — if the product truly needs random page access (admin tables), offset with a capped depth is acceptable.

Idempotency design:

```text
POST /payments
Idempotency-Key: 9f2c... (client-generated UUID per logical operation)
Server: store (key, request_hash, response, status) atomically with effect
Retry with same key -> return stored response, do not re-execute
Same key, different body -> 422/409 (key reuse error)
Keys expire after e.g. 24h; scope keys per account/endpoint
```

HTTP semantics help: GET/PUT/DELETE are idempotent by definition (PUT replaces state; DELETE of a gone resource stays gone), POST is not — hence keys on POST creates, payments, orders. Also design error shape once: `{error: {code, message, retryable}}` so clients can decide retry vs surface.

Versioning: URL version (`/v1/`) for breaking changes, additive fields without version bumps, never repurpose a field's meaning. Rate-limit and auth headers (`Authorization`, request IDs for tracing) belong in the contract from day one.

## Worked example (hypothetical)

Hypothetical timeline API at 200k read QPS, 20 items/page:

```text
GET /v1/timeline?cursor=eyJ0cyI6...&limit=20
200 { items: [...20 posts...], next_cursor: "...", has_more: true }
```

Offset alternative at depth 10,000: database reads 10,020 index entries to return 20 — 500x read amplification, and a new post inserted between page fetches shifts every subsequent page by one, duplicating an item. Cursor seek reads ~21 entries regardless of depth. Write side:

```text
POST /v1/posts        Idempotency-Key: <uuid>
201 { post_id, created_at }
(network timeout; client retries with same key)
201 { post_id, created_at }   <- same post, no duplicate
```

Server stores the key with a unique constraint in the same transaction as the post insert; a concurrent duplicate hits the constraint and waits/returns the original result. Storage cost: one small row per write, TTL-cleaned after 24–48 h.

## Comparisons & trade-offs

| Choice | Strength | Weakness |
|---|---|---|
| Offset pagination | Random page access, simple | O(offset) cost, drift under writes |
| Cursor pagination | O(limit), stable | No page jumps, opaque state |
| Idempotency keys | Safe retries on POST | Storage, expiry and scoping design |
| Natural key dedup (unique email) | No extra key store | Only works when domain has a key |
| GraphQL-style field selection | No over-fetching | Caching and cost control harder |

## Failure modes & traps

- **Unbounded list endpoints**: `GET /users` returning everything; always paginate with a max limit (e.g. 100).
- **Offset on a live feed**: duplicates/skips users can see; cursor is the default answer.
- **Idempotency key generated per retry** instead of per logical operation — defeats the mechanism entirely.
- **Returning 200 with error body**, or 500 for validation errors: breaks client retry logic and monitoring.
- **Leaking internal IDs/order** in cursors without signing: clients couple to internals, enumeration risk.

## Interview follow-ups

**Q: Client retries a payment after timeout — walk through it.**
A: Same idempotency key; server finds stored response and returns it; no second charge. If first attempt still in flight, return 409 or wait briefly.

**Q: How long to keep idempotency keys?**
A: Longer than max client retry window — 24 h typical, up to days for payments; then TTL-delete.

**Q: Cursor over data sorted by score that changes?**
A: Scores mutate, so snapshot the ranked list (materialised feed IDs with TTL) and cursor over the snapshot.

**Q: PUT vs PATCH vs POST for updates?**
A: PUT full replacement (idempotent), PATCH partial (make it idempotent by setting absolute values, not increments), POST create/action.

**Q: How do clients handle 429?**
A: Honour `Retry-After`, exponential backoff with jitter; server sheds load before queues explode.

## Deep dive — derivations, edge cases and decision rules

### Pagination cost and the exactly-once illusion, formalised

Offset pagination asks the store to produce and discard $O + L$ rows for offset $O$ and page size $L$, so cost grows linearly with depth while the useful output stays fixed; at $O = 10^6$ and $L = 20$ the read amplification is $50{,}000\times$. Cursor pagination replaces depth with a seek: an index on the sort key positions at the cursor in $O(\log N)$ comparisons and scans $L + 1$ entries, so cost is essentially independent of how deep the client has scrolled. The catch is that the cursor encodes a position in a specific ordering, so the ordering must be total — appending a unique tiebreaker such as the primary key to a timestamp sort is not decoration, because equal timestamps without a tiebreaker make page boundaries ambiguous and silently drop or repeat rows sharing that timestamp.

Idempotency addresses a different impossibility. A client that times out cannot distinguish "request never arrived" from "committed but response lost", so exactly-once delivery is unattainable; what is attainable is exactly-once effect, by making replays harmless. If each logical operation carries a key $k$ stored atomically with its effect, then for any number of retries the state transition satisfies

$$
\text{apply}(k, x) \circ \text{apply}(k, x) = \text{apply}(k, x),
$$

which is the algebraic statement clients actually need. The storage cost is one row per logical write retained for the retry horizon: at $10{,}000$ writes/s and a 24-hour retention that is $864$ million key rows, itself a partitioned, TTL-expired table — so scope keys to costly duplicates.

### Second worked example and sensitivity (hypothetical)

Hypothetical order API: 3,000 orders/s peak, average order value moderate, clients on mobile networks with a $2\%$ timeout-after-commit rate. Without idempotency keys, about $60$ orders/s would be at risk of duplication on retry — $5.2$ million ambiguous orders a day, each needing detection and refund handling. With keys retained 24 hours, the key store holds $3{,}000 \times 86400 \approx 259$ million entries at steady state; at roughly $200$ bytes per entry including index overhead that is about $52$ GB, trivially partitioned by key hash. Sensitivity: shortening retention to one hour cuts storage to about $2.2$ GB but fails the client that retries after a day offline with a queued order, recreating duplicates for exactly the users on the worst networks. Lengthening to seven days costs about $360$ GB and covers weekly retry patterns. The retention decision is therefore a product decision about the longest plausible client retry window, priced in gigabytes, Pagination sensitivity is similar: capping page size at $20$ versus $200$ changes response payload and database scan tenfold, so the cap belongs in the contract, not in client goodwill.

### Edge cases and failure analysis

Concurrent duplicates are the sharp edge: two retries arriving simultaneously must not both execute, so the key insertion needs a unique constraint and the loser must wait for or read the winner's stored response, not fail with a bare conflict that invites a third attempt. Key reuse with a different body must be rejected, since silently returning the first response to a different request corrupts client state invisibly. Cursors leak if unsigned and predictable, letting clients enumerate positions or forge access to other tenants' ranges, so sign them and bind them to the authenticated principal and query parameters; a cursor minted for one filter set replayed against another should error, not return nonsense. Mutable sort keys break cursor stability — ranking by a score that updates between pages reshuffles boundaries — so snapshot the ranked identifier list and page over the snapshot. Finally, error semantics are part of safety: a $500$ on a validation failure teaches clients to retry a request that can never succeed, amplifying load during incidents.

### Decision rules and thresholds

Default to cursor pagination whenever the collection mutates or depth can exceed a few hundred rows; reserve offset for shallow, stable, admin-style tables where page jumps are a genuine requirement, and cap offset depth regardless. Require idempotency keys on every POST whose duplicate effect costs money, inventory, or user-visible duplication, scope keys per account and endpoint, store a request hash beside the response, and retain keys beyond the maximum client retry horizon. Make PATCH set absolute values rather than increments so it is naturally replay-safe. Version only breaking changes, add fields freely, and never change a field's meaning in place. Treat rate-limit responses, retry guidance, and a single error shape as contract surface from the first version, because retrofitting them breaks the clients who needed them most.

### Sources

- IETF, RFC 9110, HTTP Semantics: https://www.rfc-editor.org/rfc/rfc9110.html
- Stripe, Idempotent Requests (API documentation): https://docs.stripe.com/api/idempotent_requests

## Cheat sheet

- Resources + verbs; meaningful status codes; one error shape with retryable flag.
- Cursor pagination: seek on (sort_key, id), fetch limit+1, opaque signed cursor.
- Offset cost O(offset) and drifts; reserve for shallow admin tables.
- Idempotency-Key per logical POST; store key+response atomically; expire ~24 h.
- Cap page size; version breaking changes; additive fields are free.
