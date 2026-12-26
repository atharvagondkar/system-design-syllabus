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

## Cheat sheet

- Resources + verbs; meaningful status codes; one error shape with retryable flag.
- Cursor pagination: seek on (sort_key, id), fetch limit+1, opaque signed cursor.
- Offset cost O(offset) and drifts; reserve for shallow admin tables.
- Idempotency-Key per logical POST; store key+response atomically; expire ~24 h.
- Cap page size; version breaking changes; additive fields are free.
