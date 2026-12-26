---
title: gRPC and Protocol Buffers vs REST/JSON
group: 2 · Fundamentals
order: 25
---
# gRPC and Protocol Buffers vs REST/JSON

> 2.1 Networking & protocols · Priority P1

## Definition

gRPC is an RPC framework running over HTTP/2, using Protocol Buffers (protobuf) interface definitions: services and messages are declared in `.proto` files, code is generated for clients and servers, and payloads are compact binary. REST/JSON is a resource-oriented style over HTTP with human-readable JSON payloads and no mandatory schema. The comparison is really typed-contract-plus-binary versus flexible-text-plus-universality.

## Intuition

Inside a datacentre, services call each other millions of times per second; payload size, serialisation CPU and contract safety dominate, and both sides are controlled by the same organisation — gRPC's home turf. At the public edge, clients are browsers and third parties you do not control; debuggability, cacheability and universal tooling dominate — REST/JSON's home turf. Most mature systems use both, with a gateway translating at the boundary.

## Diagram

```text
Browser/mobile --REST/JSON--> API gateway --gRPC/protobuf--> Services
                                   |              order/inventory/pay
                                   v
                         Deadline + cancellation propagate per hop
Internal: typed contracts, streaming, binary. Edge: cacheable, debuggable.
```

## How it works / Formal theory

Protobuf encoding: each field is a varint tag (field number + wire type) plus value; field names never travel. A message `{id: 12345, name: "ada", active: true}` is roughly 10 bytes binary versus ~40 bytes JSON, and parsing avoids text-to-number conversion. Schema evolution rules: add fields with new numbers (old readers ignore them), never reuse a deleted field number (reserve it), changing a field's type is breaking. This gives forward/backward compatibility discipline that JSON APIs must enforce by convention.

gRPC call types: unary, server-streaming, client-streaming, bidirectional streaming — all multiplexed over HTTP/2 connections with per-call deadlines, cancellation propagation and metadata (headers). Deadlines propagate across hops: remaining budget travels with the call, so downstream services stop work the caller no longer awaits.

```proto
service Inventory {
  rpc Reserve(ReserveRequest) returns (ReserveResponse);
  rpc WatchStock(WatchRequest) returns (stream StockUpdate);
}
message ReserveRequest { string sku = 1; int32 qty = 2; string idempotency_key = 3; }
```

Operational considerations: binary payloads need tooling to inspect (grpcurl, reflection); load balancing needs care because HTTP/2 connections are long-lived — use L7 balancing or client-side load balancing with service discovery, otherwise one connection pins load to one backend. Browsers cannot speak native gRPC (no control over HTTP/2 framing); gRPC-Web via proxy is the workaround, losing some streaming. REST retains advantages: HTTP caching semantics (ETag, Cache-Control, CDN), human debuggability with curl, and universal client support.

Performance framing (hypothetical orders): protobuf payloads often 2–5x smaller than equivalent JSON and serialise several times faster; at 100k internal QPS that is real CPU and bandwidth. At 100 QPS public API traffic, the difference is noise next to network RTT.

## Worked example (hypothetical)

Hypothetical checkout path: gateway (REST/JSON public) → order service → inventory, pricing, payment services (gRPC internal), 30k orders/s peak. Internal calls: 4 per order = 120k RPC/s. JSON at a hypothetical 800 B average payload and 20 µs parse each way versus protobuf 250 B and 5 µs: bandwidth 96 MB/s vs 30 MB/s, serialisation CPU roughly 4.8 cores vs 1.2 cores across the fleet — meaningful but not decisive. The decisive factors are contract safety across 40 services owned by 12 teams (generated clients, compile-time breakage instead of runtime surprises) and deadline propagation preventing cascading timeouts. Public API stays REST for third-party developers, with the gateway transcoding.

```text
browser/partner --REST/JSON--> gateway --gRPC--> order svc
                                              |-> inventory (gRPC)
                                              |-> pricing   (gRPC)
                                              |-> payment   (gRPC, deadline 800ms)
```

## Comparisons & trade-offs

| Dimension | gRPC + protobuf | REST + JSON |
|---|---|---|
| Payload | Binary, compact, fast | Text, verbose, slower parse |
| Contract | .proto schema, codegen | Convention/OpenAPI, runtime checks |
| Streaming | Native, bidirectional | SSE/WebSocket add-ons |
| Browser support | Via gRPC-Web proxy | Native |
| Caching | Weak (POST-like calls) | HTTP cache semantics, CDN |
| Debugging | Needs tooling | curl, readable logs |
| Load balancing | L7 or client-side needed | Simple L4/L7 |

## Failure modes & traps

- **Field-number reuse** in protobuf after deletion: old data decodes into wrong fields; reserve numbers.
- **L4 balancing gRPC**: one HTTP/2 connection pins all calls to one backend; fleet imbalance during deploys.
- **No deadlines**: gRPC without deadlines recreates cascading timeout failures; always set and propagate.
- **Giant messages**: protobuf is not a blob store; stream or reference object storage for large payloads.
- **Breaking JSON changes by convention**: renaming a field breaks clients silently; version or add-only discipline.

## Interview follow-ups

**Q: Public API — gRPC or REST?**
A: REST/JSON (or GraphQL) for universality and caching; gRPC internally. Transcode at gateway.

**Q: How does schema evolution work safely?**
A: Additive fields, reserved numbers, no type changes; deploy readers before writers for new fields.

**Q: Streaming use case for gRPC?**
A: Server-streaming for watch/subscribe APIs, bidirectional for interactive sessions; flow control via HTTP/2 windows.

**Q: Why is load balancing gRPC tricky?**
A: Long-lived multiplexed connections; use L7 proxy balancing per-call or client-side balancing with discovery.

**Q: When is JSON's cost irrelevant?**
A: Low QPS, human-facing APIs, cacheable GETs — debuggability and ecosystem win.

## Deeper mechanics

Contract governance is where gRPC programmes succeed or fail organisationally. A central schema repository with compatibility checks in CI, style rules (naming, pagination fields, error detail types), and deprecation policy prevents forty teams from evolving forty dialects. Standard error model matters: canonical status codes plus structured error details let clients distinguish retryable unavailability from validation failure without parsing messages. Interceptors provide the cross-cutting layer — authentication, logging, tracing, rate limiting — analogous to HTTP middleware, and should be standardised rather than reinvented per service. Versioning strategy is additive evolution within a package version, with breaking changes requiring a new package version and parallel deployment. For REST estates the equivalents are OpenAPI linting, contract tests and API review boards; the tooling differs, the governance need does not. Mentioning this layer in an interview reframes the protocol choice as an organisational decision, which is how senior engineers actually evaluate it.

## Cheat sheet

- Protobuf: field numbers on wire, compact binary, strict evolution rules.
- gRPC: HTTP/2, streaming, deadlines/cancellation propagation, codegen contracts.
- REST/JSON: universal, cacheable, debuggable; verbose, convention-based contracts.
- Default: gRPC inside, REST at edge, gateway transcodes.
- Balance gRPC at L7 or client-side; never pin via L4.
