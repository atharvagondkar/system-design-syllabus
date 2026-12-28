---
title: Load balancing per cloud: ALB/NLB vs Cloud Load Balancing vs Azure LB/App Gateway/Front Door
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 436
---
# Load balancing per cloud: ALB/NLB vs Cloud Load Balancing vs Azure LB/App Gateway/Front Door

> 18.2 Landing zones, identity & networking · Priority P1

## Definition

Cloud load balancing distributes traffic across backends with health checking, TLS termination and (at L7) content-based routing: AWS ALB/NLB/GWLB, Google Cloud Load Balancing (global and regional, external and internal), Azure Load Balancer (L4), Application Gateway (L7 regional) and Front Door (L7 global).

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   ALB/NLB vs Cloud Load Balancing vs   |
           |    Azure LB/App Gateway/Front Door     |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Pick the layer first: L4 for raw TCP/UDP throughput and client-IP preservation, L7 for HTTP routing, auth and WAF. Then pick scope: regional for data-residency and simplicity, global anycast for latency and fast regional failover. Most design errors are layer/scope mismatches, not product ignorance.

## How it works

- **AWS**: ALB (L7 HTTP/gRPC/WebSocket, path/host routing, Cognito/OIDC auth, WAF attachment), NLB (L4, static IPs, ultra-low latency, TLS passthrough or termination, client IP preservation), Gateway LB (appliance insertion). Cross-zone balancing, target groups by instance/IP/Lambda. ALB scales automatically but pre-warming matters for sudden spikes; NLB handles millions of flows.
- **GCP**: one product family with global external Application LB (anycast, Cloud CDN + Cloud Armor WAF), regional external/internal ALB, internal passthrough NLB, and proxy NLBs. Global LB backends span regions with latency-based selection; URL maps route by host/path/header. Internal ALB for service-to-service L7 inside VPC.
- **Azure**: Standard Load Balancer (L4, zonal/zone-redundant), Application Gateway v2 (L7 regional, WAF, autoscaling, private frontend options), Front Door (global L7 anycast, CDN + WAF, Private Link origins). NAT Gateway complements outbound SNAT port management.

Key mechanics: health checks (interval, thresholds, path that reflects real readiness), connection draining/deregistration delay for deploys, sticky sessions (cookie-based at L7; flow-hash at L4 — prefer stateless apps), TLS policy and certificate automation (ACM, Google-managed certs, Key Vault integration), HTTP/2 and gRPC support, WebSocket idle timeouts.

Capacity pitfalls: SNAT port exhaustion behind L4/NAT (each flow consumes a port per destination), ALB capacity units and new-connection rate limits, backend connection reuse (keep-alive) to avoid churn, and uneven AZ distribution when cross-zone is off.

```
new_connections_per_second ≈ rps / requests_per_connection (keep-alive raises the denominator)
snat_ports_needed ≈ concurrent_flows_to_same_destination (per source IP; 64k hard ceiling)
```

Observability per load balancer: request count, target response time, healthy host count, 4xx/5xx split between LB-generated and backend-generated errors, and TLS handshake failures. Alert on healthy-host count dropping toward the minimum needed for peak, not only on error rate — by the time errors spike, capacity is already gone. For internal service-to-service traffic, decide deliberately between internal L7 balancing, service mesh, and client-side balancing with discovery; running all three by accident multiplies failure modes and debugging time.

## Worked example

Hypothetical: API at 30k rps peak, p99 budget 300 ms, WebSocket notifications, gRPC internal services. Design: global L7 edge (Front Door / global ALB / CloudFront+ALB) terminating TLS with WAF and rate limiting; regional ALBs routing /api vs /ws with longer idle timeouts for sockets; internal L7 or NLB for gRPC with HTTP/2 load balancing awareness (L4 balancing pins all streams of one connection to one backend — a classic gRPC scaling bug, fixed by L7 balancing or client-side LB). Health endpoint checks DB/cache reachability with a shallow/deep split so a downstream blip does not drain every backend at once. Connection draining 30 s aligns with deploy rollout and client retry behaviour.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| L7 regional | ALB | Regional external/internal ALB | Application Gateway |
| L7 global | CloudFront + ALB | Global external ALB | Front Door |
| L4 | NLB | Passthrough/proxy NLB | Standard LB |
| WAF pairing | AWS WAF | Cloud Armor | WAF on AppGW/Front Door |
| Static IP / private | NLB static; ALB private | Forwarding rules; internal LB | Frontend IPs; private AppGW |

## Failure modes & traps

Health checks too shallow (static 200) or too deep (cascading drains); gRPC over L4 pinning; SNAT exhaustion presenting as random timeouts; idle timeouts killing long-poll/WebSocket/database connections; sticky sessions hiding stateful bugs until AZ loss; TLS certificates expiring because automation was assumed; load balancer in one AZ for a multi-AZ service; client IP lost behind proxies without X-Forwarded-For handling in logs and rate limits.

## Interview follow-ups

**Q: ALB vs NLB for a payment API?** A: ALB for HTTP semantics, WAF and auth; NLB if static IPs, client-IP preservation or non-HTTP protocols are required — sometimes NLB in front of ALB for both.

**Q: Global LB data-residency risk?** A: Anycast may route to another region; constrain backend selection by geo/policy where residency applies, or stay regional with DNS steering.

**Q: Sudden 10× traffic spike?** A: LBs scale but not instantly in all cases; pre-warm/request capacity, cache at CDN, shed load with rate limits, autoscale backends on request count per target.

**Q: mTLS to backends?** A: TLS re-encryption with backend cert validation (ALB/AppGW/Front Door options vary), or service mesh for east-west; document where plaintext exists.

**Q: Zero-downtime deploys behind LB?** A: Blue/green target groups or weighted listener rules, draining, health-gated cutover, automated rollback on error-rate alarms.

## Deep dive — derivations, edge cases and decision rules

### Detection time is a capacity variable

A target is not removed when it fails; it is removed after the health checker has accumulated enough consecutive failures. With probe interval $I$, unhealthy threshold $U$, and probe timeout $T_p$, worst-case detection is approximately

$$T_{detect} \approx U \times I + T_p, \qquad C_{surviving}=C_{total}\left(1-\frac{1}{A}\right)$$

where $A$ is the number of availability zones carrying traffic. The second relation is the one capacity plans miss: losing one of three zones removes a third of fleet capacity, so steady-state utilisation per zone must stay below roughly $66\%$ merely to absorb that loss without queueing, before allowing for the failed zone's traffic arriving as retries. Cross-zone balancing changes the arithmetic only if backends in surviving zones can actually accept the shifted connections; connection limits, thread pools, and downstream quotas are per-instance, not per-load-balancer. Health-check depth interacts with both terms: a probe that calls a shared database can mark every target unhealthy simultaneously, converting a downstream blip into $C_{surviving}=0$ even though no instance died.

### Second example: game-session UDP front door

Consider a hypothetical multiplayer title fronted by NLB-style L4 balancing (or Azure Standard LB / GCP passthrough NLB) because sessions are UDP and client addresses feed anti-cheat scoring. Peak is $180{,}000$ concurrent sessions, each sending $20$ packets per second of $180$ bytes, so ingress is $180{,}000 \times 20 \times 180 \times 8 \approx 5.2$ Gbps and $3.6$ million packets per second. Packet rate, not bandwidth, sizes the fleet: if one backend sustains $250{,}000$ pps at acceptable jitter, the fleet needs $3.6\text{M}/250\text{k} \approx 15$ backends for load, and $23$ if one of three zones must be losable while keeping per-backend load under $80\%$. Sensitivity: doubling packet size to $360$ bytes doubles bandwidth to $10.4$ Gbps but leaves backend count unchanged, whereas halving the tick rate to $10$ pps halves both pps and the required fleet to about $8$ load-bearing nodes. Flow hashing adds a further skew term: with long-lived sessions, a few heavy matches pinned to one backend cannot be rebalanced mid-flow, so plan for the $p99$ backend, not the mean.

### Where this breaks

UDP has no connection to drain, so deregistration silently black-holes in-flight sessions unless the application migrates them. L4 flow-hash stickiness similarly defeats autoscaling: new backends receive only new flows, so a flash crowd of long sessions overloads old nodes while new capacity idles. At L7, an Application Gateway or ALB idle timeout shorter than a long-poll interval produces resets that clients retry in synchrony. Global anycast (Front Door, GCP global ALB) can also route a user to a region whose backends are healthy but whose database is read-only during failover, yielding fast, successful connections to a useless tier.

### Decision rules

- If per-zone steady utilisation exceeds $60\%$ in a three-zone design, then add capacity or shed load before peak; zone loss will otherwise queue.
- If $T_{detect}$ exceeds the error-budget burn you can afford at peak request rate, then shorten $I$ or lower $U$, accepting more false-positive drains.
- If sessions outlive your scaling reaction time and cannot migrate, then choose L4 with explicit session draining in the protocol, not L7 cookie stickiness.
- If client IP is a security input, then prefer NLB/passthrough or verify forwarded-header trust end to end before using ALB/App Gateway.

One more sizing check belongs in every review: TLS termination cost. At $30{,}000$ new connections per second with full handshakes, cryptographic CPU can exceed request-processing CPU, whereas session resumption and connection reuse cut handshake share sharply. Measure new connections per second separately from requests per second on ALB, Application Gateway, and GCP external ALB dashboards, and alarm when the ratio climbs, because it usually signals a client retry storm or a broken keep-alive configuration rather than genuine growth. Front Door and CloudFront absorb much of this at the edge, which is a concrete reason to terminate TLS globally even when backends are regional.

### Sources

- [AWS Application Load Balancer introduction](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/introduction.html)
- [Google Cloud Load Balancing overview](https://cloud.google.com/load-balancing/docs/load-balancing-overview)

## Cheat sheet

- L7 for HTTP routing/WAF/auth; L4 for TCP/UDP, static IP, client-IP preservation.
- Global anycast (Front Door, GCP global ALB, CloudFront/Global Accelerator) vs regional scope is the second decision.
- gRPC needs L7 or client-side balancing; L4 pins connections.
- Watch SNAT ports, idle timeouts, health-check depth.
- Draining + weighted cutover = safe deploys.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
