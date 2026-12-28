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

## Deep dive — derivations, edge cases and decision rules

Streaming capacity is a Little's-law problem before it is a protocol problem. Concurrent streams $L = \lambda W$, where $\lambda$ is arrival rate and $W$ mean stream lifetime, but $W$ for LLM generation is itself output length divided by token rate, so anything that lengthens outputs or slows TPOT inflates connection count proportionally. Each stream also carries per-connection state at every layer — socket buffers, TLS state, gateway bookkeeping, and a bounded token buffer for slow clients. If events are emitted every $\Delta$ seconds and a client consumes at rate $\mu$ while generation produces at rate $r > \mu$, buffer occupancy grows as $(r-\mu)t$, so unbounded buffering converts slow clients into memory exhaustion; the bound must be explicit:

$$L = \lambda \cdot \frac{E[O]}{\mathrm{token\ rate}}, \qquad \mathrm{buffer}_{\max} \ge (r-\mu) \cdot T_{\mathrm{stall}}$$

Chunking interval trades smoothness against overhead: at 50 tokens/s generation, per-token events mean 50 small writes per second per stream, and with 20,000 streams that is a million writes per second across the gateway tier, each with framing and TLS record overhead. Batching to 50 ms windows cuts writes fivefold while adding at most 50 ms perceived latency, invisible against reading speed. Cancellation economics follow the same law: wasted GPU work per abandonment equals token rate times detection delay, so detection delay, not abandonment rate alone, is the controllable term. Heartbeats are the dual mechanism, distinguishing a slow-but-alive generation (long tool call, queued prefill) from a dead connection, and their interval must be shorter than the smallest idle timeout on the path.

Second quantified example (hypothetical): a writing assistant at 350 requests/s peak, mean output 900 tokens at 45 tokens/s, so mean stream lifetime is 20 seconds and concurrency is about 7,000 streams. Event batching at 40 ms gives roughly 25 events/s per stream, about 175,000 events/s gateway-wide; per-token emission would be 315,000 events/s with smaller payloads and worse write amplification. Suppose 12% of users abandon at mean 35% completion, wasting on average 13 seconds of generation each if undetected: wasted slot-seconds are $350 \times 0.12 \times 13 \approx 546$ per second, equivalent to roughly 27 continuously busy sequence slots. Sensitivity check: if mean output doubles to 1,800 tokens (long-form mode), concurrency doubles to about 14,000 streams and gateway connection limits, not GPU, may bind first. If cancellation detection delay halves from 2 seconds (polling-based) to 1 second, waste from abandonment after detection halves, but the larger win is moving from timeout-based detection at 30 seconds to socket-close detection near 100 ms, which cuts waste by more than an order of magnitude.

Edge cases beyond the usual list: HTTP/2 multiplexing means one TCP connection carries many streams, so a single lossy connection head-of-line-blocks unrelated users' tokens at the transport layer. Mobile clients switching networks change IP addresses mid-stream, breaking connections that resume logic must treat as routine rather than error. Token events containing partial JSON or code need client-side incremental parsers; naive renderers flicker or execute incomplete content. Backpressure from a single slow consumer in a shared fan-out (one generation, many viewers) forces a policy choice between dropping events for laggards and slowing everyone. Finally, moderation that must inspect complete output conflicts with streaming: either tokens are held for screening, adding latency, or users may see content later retracted, a product and policy decision that architecture cannot dodge.

Decision rules: if generation is one-way and clients are browsers or mobile apps, then default to SSE because HTTP infrastructure, proxies, and reconnection semantics already exist. If clients must steer, interrupt, or inject tool results mid-generation, then use WebSockets because bidirectional control is the actual requirement. If abandonment is measurable and GPU capacity is scarce, then invest in fast cancellation propagation before other optimisations, because detection delay multiplies waste. If output length is short (under roughly a second), then skip streaming complexity and return complete responses, because TTFT savings cannot repay connection management. If resume is promised, then buffer tokens server-side with offsets and idempotency keys from day one, because retrofitting exactly-once delivery onto auto-reconnecting clients is where double-billing bugs are born.

### Sources

- [WHATWG HTML Standard: Server-Sent Events](https://html.spec.whatwg.org/multipage/server-sent-events.html)
- [MDN: Using Server-Sent Events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events)

## Cheat sheet

- Stream via SSE; disable proxy buffering; flush per token/small batch.
- Perceived latency = TTFT; generation faster than reading feels instant.
- Concurrent streams = λ × generation time; size gateways for connections.
- Cancellation must propagate to engine within ~100 ms; meter partial tokens.
- Finish reasons explicit; partials persisted, never disguised as complete.
- Idempotency/resume tokens prevent reconnect regeneration and double billing.
