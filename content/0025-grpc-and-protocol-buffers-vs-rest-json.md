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

## Deep dive — derivations, edge cases and decision rules

### Where the bytes and cycles actually go

Protobuf's compactness comes from two choices: field names never travel (each field is a tag varint encoding field number and wire type), and integers use variable-length encoding, so small values cost one byte instead of four or eight. A message with $f$ fields costs roughly the sum over fields of tag bytes plus value bytes, whereas JSON pays for quoted field names, punctuation, and decimal text for numbers on every message. For a record like an order line with a dozen numeric fields, the ratio commonly lands between two and five times in protobuf's favour, and parsing avoids text-to-number conversion entirely, which is where much of the CPU saving lives. The honest capacity model compares total cost per second at call rate $q$:

$$
\text{bandwidth} = q \times \text{payload}, \qquad \text{cores} \approx q \times t_{\text{serialise+parse}}
$$

At low $q$ both terms are noise beside network round trips; at $q$ in the hundreds of thousands they size fleets. Schema evolution is the other formal mechanism: because fields are identified by number, adding a field is safe (old readers skip unknown numbers), deleting one requires reserving its number forever, and changing a field's type or reusing a number corrupts interpretation silently. JSON APIs have no equivalent enforcement, so the same discipline must be imposed by review, contract tests, and versioning policy.

gRPC layers RPC semantics on HTTP/2: multiplexed streams, per-call deadlines that propagate as remaining budget across hops, cancellation, and metadata. Deadline propagation deserves emphasis because it changes failure behaviour: if the caller's budget is $D$ and elapsed time is $e$, downstream receives $D - e$, so work stops when nobody is waiting for it instead of piling up behind an already-failed request.

### Second worked example (hypothetical): sensitivity to call rate and payload

Hypothetical: two internal services exchange inventory checks. JSON payload averages 600 bytes with 15 microseconds of combined serialise/parse CPU per call; protobuf averages 180 bytes with 4 microseconds. At $q = 5{,}000$ calls per second, bandwidth is 3 MB/s versus 0.9 MB/s and CPU is 0.075 versus 0.02 cores — irrelevant either way, so choose on contract and tooling grounds. At $q = 400{,}000$ calls per second, bandwidth becomes 240 MB/s versus 72 MB/s (roughly 1.9 versus 0.6 Gbit/s) and CPU becomes 6 versus 1.6 cores per side; across a fleet of such pairs this is real money and real headroom. Sensitivity to payload shape matters too: messages dominated by one large string or byte blob compress the ratio toward one, because both formats carry the blob nearly verbatim, while messages with many small numeric fields maximise protobuf's edge. Compression narrows the bandwidth gap further for JSON but adds CPU on both sides, partially cancelling the saving it was meant to create.

### Edge cases and failure analysis

The classic gRPC production failure is load imbalance: HTTP/2 multiplexes many calls over one long-lived connection, so layer-4 balancing pins a client's entire call volume to one backend, and deploys or autoscaling events leave the fleet skewed until connections recycle. Layer-7 balancing or client-side balancing with service discovery is required, plus maximum connection age. Giant messages are the second trap: protobuf is not a blob store, default message-size limits exist for a reason, and streaming or object-storage references beat embedding megabytes in an RPC. Unknown fields cut both ways — they enable safe evolution but can silently drop data when an old intermediary re-serialises a message it only partly understands. On the REST side, the symmetric failures are silent breaking changes (a renamed field, a number becoming a string), cache poisoning through wrong cache headers, and chatty resource graphs that force clients into waterfall requests. Browser constraints remain absolute: native gRPC needs HTTP/2 framing control browsers do not expose, so public web traffic needs REST, GraphQL, or a gRPC-Web proxy with reduced streaming.

### Decision rules

- Default to gRPC between services you control when call rates are high, contracts are shared across teams, or streaming and deadline propagation matter.
- Keep REST/JSON at public and browser edges where cacheability, debuggability with curl, and universal clients outweigh payload cost.
- Below roughly a few thousand calls per second per pair, decide on governance and tooling, not serialisation benchmarks.
- Enforce protobuf hygiene in CI: reserved numbers for deleted fields, no type changes, compatibility checks on every schema change.
- Balance gRPC at layer 7 or client-side, cap connection age, and always set deadlines; an RPC without a deadline is a cascading-failure invitation.
- Stream or reference large payloads; never embed blobs in unary RPC messages.

### Sources

- [gRPC documentation: Introduction to gRPC](https://grpc.io/docs/what-is-grpc/introduction/)
- [Protocol Buffers documentation: Encoding](https://protobuf.dev/programming-guides/encoding/)

## Cheat sheet

- Protobuf: field numbers on wire, compact binary, strict evolution rules.
- gRPC: HTTP/2, streaming, deadlines/cancellation propagation, codegen contracts.
- REST/JSON: universal, cacheable, debuggable; verbose, convention-based contracts.
- Default: gRPC inside, REST at edge, gateway transcodes.
- Balance gRPC at L7 or client-side; never pin via L4.
