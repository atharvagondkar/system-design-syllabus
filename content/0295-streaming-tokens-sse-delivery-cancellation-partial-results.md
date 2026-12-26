---
title: Streaming tokens: SSE delivery, cancellation, partial results
group: 15 · AI/ML system design
order: 295
---
# Streaming tokens: SSE delivery, cancellation, partial results

> 15.1 LLM inference serving · Priority P0

## Definition

Token streaming delivers generated output incrementally to clients — typically Server-Sent Events (SSE) over HTTP, sometimes WebSockets — so users see text as it is produced instead of waiting for full completion. The design surface includes time-to-first-token optimisation, chunking/batching of token events, client disconnect and cancellation propagation to the GPU, partial-result persistence and billing, and reconnection/resume semantics.

## Intuition

Perceived latency is dominated by first token and steady flow, not total completion. Streaming converts a 20-second wait into a 0.5-second wait plus reading time. But it turns a simple request-response into a long-lived connection with failure modes at every layer — proxies buffering, clients vanishing, generators needing to stop — each of which must be designed rather than discovered.

## Diagram

```
[GPU engine] --tokens--> [SSE stream] --> [Client renders incrementally]
        disconnect -> cancel generation; persist partial + finish_reason
```

## How it works / Formal theory

SSE is the default transport: one-way server→client text events over HTTP/1.1 or HTTP/2, simple through proxies if buffering is disabled (`Cache-Control: no-cache`, `X-Accel-Buffering: no`, flush per event), with automatic client reconnection semantics that must be tamed (a reconnect must not regenerate and double-bill). WebSockets add bidirectional control (cancel, steer) at higher infrastructure cost. Token events are usually batched slightly — every token or every ~20–50 ms — balancing smoothness against per-event overhead; detokenisation must handle multi-byte UTF-8 split across tokens and markdown/code rendering incrementally.

```
perceived latency ~= TTFT; reading keeps pace if TPOT < human reading rate
  (~15-25 tokens/s reading vs typical 30-80 tokens/s generation)
connection load: concurrent streams = arrival_rate x mean_generation_seconds
  1000 req/s x 12 s = 12k concurrent connections per tier to provision
cancellation path: client disconnect -> gateway -> engine abort -> free KV/batch slot
```

Cancellation propagation is an economics feature: abandoned generations burn GPU until noticed. Engines check abort flags each iteration; gateways detect socket close promptly; billing meters tokens actually generated, with policy for partial output. Partial results need product semantics: persist partial answer with `finish_reason: cancelled/length/error`, allow resume/regenerate, and never present truncated output as complete. Backpressure: slow clients must not stall engine batching; buffer bounded per connection, drop/coalesce events, or disconnect laggards.

## Worked example

Hypothetical: chat API, 1,000 req/s peak, mean generation 12 s, TTFT SLO p95 800 ms, TPOT 25 ms (40 tokens/s). Concurrent streams ≈ 12,000; gateway tier sized for connection count and file descriptors, not CPU. Streaming cuts perceived wait from ~12 s to <1 s. Disconnect analysis (hypothetical): 8% of users abandon mid-generation at mean 40% completion; without cancellation propagation each wastes ~7 s of batch slot; with abort within 100 ms of disconnect, recovered capacity ≈ 1,000 × 0.08 × 7 s ≈ 560 slot-seconds/s — equivalent to several GPUs. Billing: meter generated tokens including partials, disclose policy; idempotency key per request prevents reconnect-triggered regeneration. Load balancers configured for long-lived connections: idle timeouts above max generation, no response buffering, HTTP/2 stream limits accounted.

## Comparisons & trade-offs

| Transport | Direction | Proxy friendliness | Reconnect | Fits |
| --- | --- | --- | --- | --- |
| SSE | Server→client | Good if buffering off | Built-in (tame it) | Token streaming default |
| WebSocket | Bidirectional | Needs upgrade support | Manual | Interactive agents, steering |
| Chunked HTTP / gRPC stream | Server→client | Varies | Manual | Service-to-service |
| Polling | Client pull | Universal | Natural | Batch jobs, simple clients |
| Non-streaming | — | Universal | Retry whole | Short outputs, APIs |

## Failure modes & traps

- **Proxy/LB buffering** silently defeating streaming — tokens arrive in one lump; test through the real edge path, set flush headers.
- **Zombie generations** after disconnect burning GPU and billing users; cancellation must reach the engine, verified by metrics.
- **Reconnect regeneration**: SSE auto-reconnect replays request, double-generating and double-billing without idempotency/resume tokens.
- **Partial output presented as final**, especially truncated code/JSON breaking downstream parsers; explicit finish reasons.
- **Slow-client backpressure** stalling shared engine loops; bounded per-connection buffers.
- **UTF-8/markdown split corruption** from naive per-token forwarding.
- Idle-timeout kills on long generations at LB/gateway layers configured for normal APIs.

## Interview follow-ups

**Q: SSE vs WebSocket for chat?** A: SSE for token delivery simplicity and HTTP infrastructure; WebSocket when client must steer/cancel/interject mid-generation or multiplex streams.
**Q: How do you bill partial generations?** A: Meter tokens generated until abort; policy disclosed; idempotency prevents double charge on reconnect.
**Q: TTFT optimisation levers?** A: Queue priority, prefix caching, chunked prefill, smaller first-chunk, regional placement; measure queue vs prefill split.
**Q: Client disconnects — exact sequence?** A: Gateway detects close, signals engine abort, engine frees KV and batch slot next iteration, partial persisted with cancelled reason, metrics record wasted tokens.
**Q: Resume after network drop?** A: Server buffers generated tokens per request ID for a window; reconnect with offset replays missed events instead of regenerating.

## Operational notes

Client SDK design completes the picture: automatic reconnection with resume offsets, heartbeat events to distinguish slow generation from dead connections, and clear callbacks for token, completion, and error states. Heartbeats every fifteen to thirty seconds also keep intermediaries from closing idle-looking streams during long tool calls or queue waits. Document maximum generation duration and idle timeouts in the API contract so client teams set their own timeouts coherently instead of guessing.

## Cheat sheet

- Stream via SSE; disable proxy buffering; flush per token/small batch.
- Perceived latency = TTFT; generation faster than reading feels instant.
- Concurrent streams = λ × generation time; size gateways for connections.
- Cancellation must propagate to engine within ~100 ms; meter partial tokens.
- Finish reasons explicit; partials persisted, never disguised as complete.
- Idempotency/resume tokens prevent reconnect regeneration and double billing.
