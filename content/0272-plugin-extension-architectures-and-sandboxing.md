---
title: Plugin/extension architectures and sandboxing
group: 13 · Architecture patterns
order: 272
---
# Plugin/extension architectures and sandboxing

> 13.2 Tenancy, regions & platforms · Priority P2

## Definition

A plugin architecture lets third-party or separately-deployed code extend a host product through a defined API surface — hooks, extension points, and capability grants — without modifying the host. Sandboxing is the isolation layer that makes this safe: restricting what plugin code can access (filesystem, network, memory, CPU, host internals) so a buggy or malicious plugin cannot compromise the host or other tenants. Examples range from browser extensions and VS Code extensions to Shopify Functions, Slack apps, database user-defined functions, and WASM-based plugin systems (Envoy filters, Extism).

## Intuition

Plugins convert a product into a platform: value grows with other people's code. But every plugin is untrusted code running near your data. The design tension is power versus blast radius — a rich API makes plugins useful and dangerous in equal measure. The mature answer is capability-based design: plugins receive narrow, explicit permissions (read orders, write a metafield, call these two endpoints) rather than ambient authority over the whole system.

## Diagram

```
[Host app] --> [Plugin sandbox: quotas, no ambient creds] --> [Result]
   isolation: process/microVM/WASM; egress allowlist, CPU/time caps
```

## How it works / Formal theory

Isolation mechanisms form a spectrum. **In-process** plugins (shared library, same runtime) are fastest and least safe — a crash or memory bug kills the host. **Separate processes** with IPC add crash isolation and OS-level resource limits (cgroups, seccomp). **MicroVMs** (Firecracker) give hardware-virtualised isolation with ~100 ms boot, used for multi-tenant code execution. **WebAssembly** sandboxes run near-native speed with a capability model: the module can only call host functions explicitly imported, memory is linear and bounds-checked, and fuel/epoch metering caps CPU. Deterministic resource accounting is the formal core:

```
quota enforcement: CPU_ms <= budget, memory <= cap, wall_time <= deadline
capability check: every host call verified against plugin's granted scopes
egress: allowlisted hosts only; no ambient network, DNS, or metadata endpoint
```

The API surface design matters as much as isolation: versioned extension points, declarative manifests declaring requested permissions (reviewed at install), data passed as scoped DTOs rather than live object graphs, and event hooks with timeouts so a slow plugin cannot stall the host request path — or explicit decisions about which hooks are synchronous (checkout validation) versus asynchronous (post-order sync). Multi-tenancy multiplies everything: per-tenant plugin quotas, noisy-neighbour limits, and per-plugin observability so you can attribute latency and errors to the extension, not the platform.

## Worked example

Hypothetical: an e-commerce platform lets merchants install discount-logic plugins executed during checkout, budget 50 ms added latency at p99, 2,000 checkouts/s peak. Design: plugins compile to WASM, run in a pooled sandbox runtime co-located with checkout service, receive a cart DTO (items, totals, customer segment — no PII beyond need), return a discount decision. Fuel metering caps each execution at, say, 10M instructions; memory capped at 64 MB; no network access — external data must be pre-synced into a plugin-readable key-value store. Hypothetical load maths: 2,000/s × 8 ms mean CPU = 16 CPU-seconds/s ≈ 16 cores dedicated to plugins, so pool sizing and per-merchant rate limits (a single merchant's plugin cannot consume the fleet) become capacity line items. A plugin exceeding budget is killed, checkout proceeds without the discount, and the merchant sees an error dashboard — fail-open for revenue path, with the failure visible.

## Comparisons & trade-offs

| Isolation | Startup | Overhead | Safety | Examples |
| --- | --- | --- | --- | --- |
| In-process | None | Minimal | Poor | WordPress plugins, DB UDFs |
| Separate process | 10s of ms | IPC per call | Good with seccomp/cgroups | VS Code extension host |
| WASM sandbox | ~ms (pooled) | Low | Strong capability model | Shopify Functions, Envoy |
| MicroVM | ~100 ms | Medium | Strongest | Lambda, Fly Machines |
| Remote webhook/API | Network RTT | High latency | Host untouched | Slack apps, Zapier |

## Failure modes & traps

- **Ambient authority**: plugin inherits host credentials or DB access; one compromised plugin exfiltrates everything. Scope tokens per plugin, per tenant, short-lived.
- **SSRF through plugins**: unrestricted egress reaches cloud metadata endpoints (169.254.169.254) and internal services; allowlist egress and block private ranges.
- **Resource exhaustion**: infinite loops, memory bombs, fork bombs — quotas must cover CPU, memory, wall time, output size, and call rate, enforced outside plugin control.
- **Synchronous hook coupling**: a slow plugin in the checkout path becomes your p99; timeouts, circuit breakers, and fail-open/closed policy per hook are required.
- **API versioning debt**: extension points are public contracts; breaking them breaks the ecosystem. Version, deprecate slowly, run compatibility tests against top plugins.
- **Supply-chain risk**: typosquatted or hijacked plugin packages; signing, review, and permission-diff alerts on updates.
- Leaking cross-tenant data through shared caches, logs, or error messages that echo other merchants' payloads.

## Interview follow-ups

**Q: WASM vs containers for untrusted code?** A: WASM starts faster, denser, capability-based by default, but language/tooling limits and no syscalls; containers/microVMs run anything with stronger OS isolation at higher overhead. Latency-critical hooks favour WASM.
**Q: Plugin needs external API data at checkout. How?** A: No live egress in the hot path; sync data ahead into scoped storage, or allow allowlisted egress with tight timeouts and caching — and price the latency honestly.
**Q: How do you review permissions?** A: Manifest declares scopes; install UI shows them; sensitive scopes need platform review; runtime enforces regardless of review quality.
**Q: A popular plugin starts timing out. Response?** A: Per-plugin metrics identify it, circuit-breaker sheds its executions, merchant notified, platform unaffected — attribution is designed in from day one.
**Q: Multi-tenant fairness?** A: Per-tenant concurrency and CPU quotas, queueing per tenant, and bulkheads so one merchant's sale event cannot starve others.

## Cheat sheet

- Capability-based permissions: narrow scopes, no ambient authority, short-lived tokens.
- Isolation ladder: in-process < process < WASM < microVM; pick by trust and latency budget.
- Enforce CPU/memory/time/egress quotas outside the plugin; meter fuel for WASM.
- Sync hooks need timeouts + fail-open/closed policy; prefer async where possible.
- Version extension APIs like public contracts; sign and review plugins.
- Per-plugin observability and per-tenant quotas contain noisy neighbours.
