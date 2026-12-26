---
title: Service mesh and sidecar proxies
group: 3 · Load balancing & traffic
order: 54
---

# Service mesh and sidecar proxies

## Definition

A service mesh is an infrastructure layer that moves service-to-service communication concerns — mutual TLS, retries, timeouts, circuit breaking, load balancing, traffic splitting, and telemetry — out of application code into proxies deployed alongside each service. In the sidecar model (Istio/Envoy, Linkerd), every pod gets a proxy container intercepting inbound and outbound traffic; a control plane distributes configuration, certificates, and policy to all proxies. Ambient/sidecarless models (Istio ambient, Cilium) move some functions to per-node proxies to cut overhead.

## Intuition

Without a mesh, every service team reimplements the same networking plumbing in every language — like every house generating its own electricity with its own wiring standards. The mesh is the grid: uniform, centrally managed, observable. The cost is also grid-like: another layer that can fail, consume resources in every pod, and confuse debugging when a request's behaviour is decided by proxy configuration rather than visible code. Meshes pay off at organisational scale, not for three services.

## Diagram

```text
Service A --> [sidecar proxy] ==mTLS==> [sidecar proxy] --> Service B
                    ^                            ^
Control plane ------+-- config: routes, retries, policy, certs
Data plane (sidecars): traffic mgmt, telemetry, security per hop.
Cost: extra hop latency + CPU per pod; ambient mode removes sidecar.
```

## How it works / Formal theory

Data plane mechanics: traffic is redirected (iptables/eBPF) through the sidecar, which terminates mTLS from peers, applies routing rules (weights for canary, header-based routing), enforces retries/timeouts/circuit breaking, balances across endpoints with outlier detection, and emits metrics/traces with consistent labels. Identity is cryptographic: SPIFFE-style workload identities in certificates, rotated automatically by the control plane, enabling authorisation policy like 'only checkout may call payments' enforced at the proxy regardless of application bugs. This uniform mTLS-everywhere is often the primary adoption driver for compliance.

Costs are measurable. Each hop adds proxy processing — typically 0.5–3 ms latency and meaningful CPU/memory per pod; a sidecar requesting 100–500 MB RAM across 1,000 pods is 100–500 GB of fleet memory for plumbing. Two proxies per hop (source and destination sidecars) double the tax. Operational complexity is real: control-plane upgrades, config debugging (why did this route 503?), and version skew between sidecars. Ambient mode and eBPF-based meshes reduce per-pod overhead by sharing node-level proxies, trading some isolation granularity.

Adoption calculus: a mesh earns its keep when many teams/services need uniform security and traffic policy, polyglot stacks make library-based approaches (Finagle, gRPC interceptors) inconsistent, and platform team capacity exists to run it. For small systems, library-level resilience plus a gateway is simpler. The failure-mode shift matters too: misconfigured mesh policy can blackhole traffic fleet-wide, so config rollout needs the same canary discipline as code.

```text
per-hop tax ≈ 2 sidecars x (0.5-3 ms + CPU); memory ≈ sidecar_RAM x pod_count
identity: SPIFFE cert per workload, auto-rotated, mTLS on every hop
control plane: config + certs + policy; data plane: Envoy/Linkerd proxies
```

```text
Service A ─▶ [sidecar] ══mTLS, retries, LB══▶ [sidecar] ─▶ Service B
                    ▲ config/certs/policy from control plane (Istiod etc.)
```

## Worked example

Hypothetical: a platform runs 220 services, 1,800 pods, in three languages. Before a mesh, mTLS coverage is 40% and retry policies vary wildly; a compliance deadline requires encryption and service-level authorisation everywhere. Sidecars at 150 MB average add about 270 GB RAM fleet-wide and roughly 1.5 ms p50 per hop; with an average of 4 hops per user request, added latency is about 6 ms against a 300 ms budget — acceptable. In return, canary deploys become traffic-weight changes, every hop emits uniform golden-signal metrics, and authorisation policy is enforced even when a service forgets to check. The same mesh for a 6-service startup would be pure overhead; the deciding variable is fleet size and uniformity need, not fashion.

## Comparisons & trade-offs

| Approach | Where policy lives | Overhead | Consistency | Best fit |
|---|---|---|---|---|
| Libraries/interceptors | Each service's code | Lowest latency | Per-language drift | Small fleets, single stack |
| Sidecar mesh | Per-pod proxy | RAM/CPU per pod, ms per hop | Uniform, central | Many services, compliance needs |
| Ambient/node proxy mesh | Per-node proxy | Lower per-pod cost | Uniform, central | Large fleets cost-sensitive |
| API gateway only | Edge | Edge only | No internal coverage | External traffic policy |
| eBPF/CNI-level | Kernel/node agent | Low | L4 strong, L7 varies | Network policy, observability |

## Failure modes & traps

- Adopting a mesh for a handful of services and spending more time operating proxies than building product.
- Retry policies at every hop multiplying: 3 retries × 4 hops = up to 81 attempts at the leaf; budget retries globally.
- Sidecar resource requests ignored in capacity planning, so pods OOM or nodes fill with plumbing instead of work.
- Debugging without proxy visibility: application logs say success while sidecar config drops traffic; learn the proxy's admin/metrics endpoints.
- Control-plane or config push failures treated as impossible; stage policy changes like code deploys.

## Interview follow-ups

**Q: Mesh or libraries for resilience patterns?**

Libraries have lower overhead and simpler debugging but drift across languages/teams. Mesh gives uniform enforcement and identity. Fleet size, polyglot degree, and compliance pressure decide.

**Q: What does mTLS in a mesh actually guarantee?**

Workload identity and encryption on every hop, with automatic cert rotation, plus authorisation policy by identity. It does not fix application-level authorisation bugs inside a service.

**Q: How do you control retry amplification in a mesh?**

Set retry budgets per service, only retry idempotent operations, use hedging sparingly, and ensure timeouts shrink across hops so total attempts stay bounded.

**Q: Sidecar vs ambient mode?**

Sidecars isolate per pod but cost RAM/CPU per pod; ambient shares node-level proxies (ztunnel) with optional waypoint proxies for L7 policy, cutting overhead at some granularity cost.

**Q: What is the mesh's blast radius?**

A bad global policy or control-plane bug can affect all service communication. Mitigate with staged config rollout, policy testing in CI, and keeping the data plane running on last-known config if the control plane dies.

## Cheat sheet

- Mesh = sidecar/node proxies + control plane for mTLS, traffic policy, telemetry.
- Value scales with service count, polyglot drift, and compliance needs.
- Budget per-hop latency and per-pod RAM; two sidecars per hop.
- Retry budgets must be global or hops multiply attempts.
- Operate config like code: canary, test, and plan control-plane failure.
