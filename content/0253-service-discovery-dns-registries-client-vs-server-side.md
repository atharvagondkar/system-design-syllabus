---
title: Service discovery: DNS, registries, client vs server-side
group: 13 · Architecture patterns
order: 253
---
# Service discovery: DNS, registries, client vs server-side

## Definition
Service discovery is how a caller finds healthy instances of a dependency in an environment where instances are ephemeral — containers and VMs come and go, IPs change, autoscaling shifts capacity minute to minute. Mechanisms: DNS (name resolves to instance IPs or a virtual IP), a service registry (Consul, etcd, Eureka, Kubernetes API) that instances register with and health-check against, and load-balancer-mediated discovery. The architectural choice is client-side discovery (caller queries registry, picks an instance, load-balances itself) versus server-side discovery (caller hits a stable load balancer/gateway that routes to instances).

## Intuition
Hardcoded hostnames assume a static world. In dynamic infrastructure the question 'where is payments?' has a different answer every minute, and some of those answers are instances currently dying. Discovery is the phone book plus health information, and its freshness and failure behaviour determine whether deploys and instance failures are non-events or outages.

## Diagram

```
[Client] --> [Registry / DNS: healthy instances] --> [Service instance]
                    ^  health checks, deregister on failure
[Instances] --------+
```

## How it works / Formal theory
**Registration and health.** Instances register on startup (self-registration) or the platform registers them (Kubernetes endpoints from pod readiness; third-party registration by a registrar). Health checks gate inclusion: readiness (can serve now) distinct from liveness (should be restarted). Deregistration on shutdown plus connection draining prevents sending traffic to terminating instances; the gap between failure and detection (health-check interval × threshold) is the window where callers hit dead instances — retries and outlier ejection cover it.

**Client-side discovery.** Caller (or its sidecar/library) watches the registry, maintains the instance list, and load-balances with algorithms like round-robin, least-requests, power-of-two-choices, locality-aware routing. Strengths: no extra hop, smart routing (retries, circuit breaking, zone affinity in the client/mesh), scales with callers. Costs: discovery logic in every client/language (hence sidecar proxies/service mesh — Envoy receiving endpoints via xDS), registry load from many watchers, and stale-cache behaviour must be designed (serve last-known endpoints if registry is unreachable).

**Server-side discovery.** Caller resolves one stable name/VIP; a load balancer (cloud LB, Kubernetes Service via kube-proxy/IPVS, API gateway) distributes to healthy instances. Simpler clients, centralised policy; extra hop, LB as potential bottleneck/SPOF (mitigated by managed/anycast LBs), and less client routing intelligence. DNS-based variants (Route 53, CoreDNS headless services) return multiple IPs with TTLs; clients cache beyond TTL, ignore health granularity, and load-balance poorly — acceptable for coarse routing, weak for fine-grained balancing.

**Consistency and failure.** Registries favour availability: stale endpoint lists during partitions are preferable to no discovery. Design callers to tolerate stale entries (connect timeouts, retries to another instance, outlier detection ejecting failing endpoints). Discovery data is eventually consistent by nature; pretending otherwise creates brittle systems. Multi-region: global discovery (GeoDNS/anycast, global LB) routes to a region, local discovery within it; failover shifts region weights.

## Worked example
Hypothetical: a payments service runs 40 instances across 3 AZs, autoscaling 20–80 daily, deploys replacing instances hourly. Kubernetes Service (server-side, ClusterIP) fronts it for most callers — simple, health-gated by readiness probes. Latency-critical checkout path instead uses mesh sidecars with client-side endpoint lists: power-of-two-choices balancing, zone-local preference (cross-AZ traffic costs money and milliseconds), outlier ejection after 5 consecutive errors, retries only on connection failure before request sent. Registry/API outage drill: sidecars keep last-known endpoints, new instances simply do not receive traffic until discovery recovers — degraded, not down. Detection maths: readiness probe 5 s interval, failure threshold 3 → dead instance removed within ~15 s; at 2,000 rps across 40 instances, worst case ~750 requests routed to the dying instance in that window, absorbed by retries/ejection rather than user errors.

## Comparisons & trade-offs
| Mechanism | Routing intelligence | Client complexity | Failure behaviour | Fits |
|---|---|---|---|---|
| DNS (TTL-based) | Minimal; client caches | Lowest | Stale answers, poor balancing | Coarse/global routing |
| Server-side LB / K8s Service | Central policy | Low | LB HA is critical | Default for most services |
| Client-side registry + library | High (locality, retries, ejection) | Per-language libraries | Stale cache tolerated | Polyglot pain; legacy estates |
| Service mesh sidecar (xDS) | High, uniform | Sidecar overhead | Last-known endpoints | Large microservice fleets |
| Global LB / GeoDNS / anycast | Region selection | Low | DNS TTL delays failover | Multi-region entry |

## Failure modes & traps
- **Long DNS TTLs** pinning clients to dead instances long after failover.
- **Health checks that lie**: readiness passing while the instance cannot reach its database, or liveness killing slow-but-healthy instances into a restart loop.
- **No draining on shutdown**: terminating instances receiving new requests during every deploy.
- **Registry as hard dependency**: callers failing closed when discovery is briefly unreachable instead of using last-known endpoints.
- **Discovery without load-balancing thought**: all clients picking the first registry entry, hot-spotting one instance.
- **Ignoring locality**: cross-AZ chatter adding latency and data-transfer cost on every hop.

## Interview follow-ups
**Q: Client-side or server-side discovery?** A: Server-side (LB/Kubernetes Service) by default for simplicity. Client-side via mesh sidecars when you need locality-aware routing, advanced retries/ejection, or to avoid LB hop costs at scale.

**Q: How fresh must discovery data be?** A: Fresh enough that dead instances stop receiving traffic within seconds, but callers must tolerate staleness with timeouts/retries/ejection. Availability of discovery beats perfect consistency.

**Q: Readiness vs liveness probes?** A: Readiness gates traffic (fail = removed from endpoints, not restarted); liveness gates restart (fail = kill). Confusing them causes either traffic to broken instances or restart loops.

**Q: What happens when the registry dies?** A: Existing callers use cached/last-known endpoints and keep working; new instances do not join, dead ones are ejected client-side. Discovery outage should degrade churn, not stop traffic.

**Q: DNS-based discovery limits?** A: TTL caching beyond control, no health/weight granularity per instance, poor client balancing. Fine for region-level routing, weak as the only mechanism inside a fleet.

## Deep dive — derivations, edge cases and decision rules

**Staleness as a queueing budget.** Discovery error is not binary; it is the product of churn and propagation delay. Let instances join or leave at rate $\lambda_c$ per second, let $T_p$ be the time for a change to reach a given caller (probe interval, registry propagation, client cache refresh, and any DNS TTL in series), and let the fleet contain $N$ endpoints. The expected number of stale entries a caller holds is approximately $\lambda_c T_p$, so the fraction of its endpoint list that is wrong is $\lambda_c T_p/N$. If requests arrive at rate $R$ and stale entries are chosen roughly uniformly, misrouted attempts per second are:

$$M \approx R \cdot \frac{\lambda_c T_p}{N}$$

This derivation explains why the same 30-second TTL is harmless in a stable fleet and destructive during a rolling deploy: $\lambda_c$ spikes exactly when correctness matters most. It also separates two remedies that are often conflated. Shortening $T_p$ reduces stale entries, while retries, connect timeouts, and outlier ejection reduce the user-visible cost of each stale entry. A caller with no retry budget needs much fresher discovery than one that can cheaply try a second endpoint. Power-of-two-choices helps load balance but does not fix staleness; if both sampled endpoints are newly dead, the request still fails, with probability roughly $(\lambda_c T_p/N)^2$ under independence, which is why ejection state must be learned quickly per client. There is also a detection floor: with probe interval $I$ and failure threshold $k$, mean detection delay is at least $kI/2$ even with instant propagation, so tuning propagation below that floor buys nothing until probes are tightened, and tightening probes trades false positives during GC pauses against faster removal.

**Second example (hypothetical).** A search service has $N=120$ instances, $R=18{,}000$ requests per second, and deploys replace 2 instances per minute, so $\lambda_c\approx0.033$ per second. With $T_p=45$ seconds from a 30-second DNS TTL plus probe and cache delays, stale entries average $1.5$, or 1.25% of the list, giving about 225 misrouted attempts per second before retries. Sensitivity check: if deploy churn doubles to 4 replacements per minute, misroutes double to roughly 450 per second; if instead $T_p$ halves to 22.5 seconds through watch-based endpoint updates, misroutes halve to about 112 per second even at the original churn. Doubling fleet size to 240 at fixed churn also halves the stale fraction, but doubling traffic at fixed fleet size doubles absolute misroutes, so alert on misroute rate, not only percentage. If retries succeed 99% of the time on a second endpoint, user-visible failures fall to about 2 per second, which may be acceptable, but the retry traffic itself adds load to survivors during the deploy.

**Edge cases beyond the usual list.** Endpoint lists can be correct yet unusable when every listed instance sits in a zone whose network path from the caller is partitioned, so locality and failure-domain labels matter, not just IP addresses. IPv4/IPv6 dual-stack answers may send some clients down a broken address family first. A registry returning endpoints in deterministic order can synchronise client retries into a thundering herd against the next entry. Health checks through a sidecar may pass while the application thread pool is saturated, making readiness a statement about process existence rather than capacity. Deregistration during scale-in can shrink the list faster than long-lived HTTP/2 or gRPC connections rebalance, leaving surviving instances hot because existing streams never move. A newly scaled fleet can also receive traffic before caches warm, so discovery correctness creates a cold-start overload that looks like a discovery failure.

**Decision rules.** If clients are polyglot and routing needs are ordinary, then choose server-side discovery because one load balancer policy beats twelve client libraries drifting apart. If cross-zone cost or tail latency dominates and a mesh already exists, then choose client-side endpoint lists because locality, ejection, and retry policy can be enforced per request. If $M$ above exceeds your retry budget during deploys, then shorten propagation before adding instances because churn times delay, not fleet size alone, creates the errors. If the registry cannot be made highly available, then require last-known endpoint caching because discovery must fail open to slightly stale routing rather than closed to no routing. If connections are long-lived, then add connection-age limits or rebalancing because endpoint updates alone will not move existing streams.

### Sources
- [Kubernetes Services](https://kubernetes.io/docs/concepts/services-networking/service/)
- [Envoy service discovery](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/service_discovery.html)

## Cheat sheet
- Registration + readiness health gates endpoints; draining on shutdown; detection window = interval × threshold.
- Server-side LB/K8s Service default; client-side/mesh for locality, retries, outlier ejection.
- Callers tolerate stale endpoints: timeouts, retry-elsewhere, ejection; last-known cache if registry down.
- DNS for coarse/global routing; TTLs limit failover speed and balancing quality.
- Zone-local routing saves latency and cross-AZ transfer cost.
