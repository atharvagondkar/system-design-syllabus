---
title: DNS and traffic steering per cloud: Route 53 vs Cloud DNS vs Azure DNS/Traffic Manager/Front Door
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 435
---
# DNS and traffic steering per cloud: Route 53 vs Cloud DNS vs Azure DNS/Traffic Manager/Front Door

> 18.2 Landing zones, identity & networking · Priority P1

## Definition

Cloud DNS and traffic steering decide which endpoint a client reaches: authoritative DNS (Route 53, Cloud DNS, Azure DNS), health-checked failover, latency/geo routing, and global load balancing at L7 (CloudFront/ALB, Google Cloud Load Balancing, Azure Front Door / Traffic Manager). DNS steering is coarse and cached; anycast L7 steering is precise and fast.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |     Route 53 vs Cloud DNS vs Azure     |
           |     DNS/Traffic Manager/Front Door     |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Every request starts with a name lookup. Whoever controls resolution and the first hop controls failover speed, regional affinity and a surprising amount of perceived performance. The design question is how much steering happens in DNS (TTL-bound, client-cached) versus at a global anycast edge (per-request, health-aware).

## How it works

DNS layer:
- **Route 53**: public/private hosted zones, routing policies (weighted, latency, geolocation, failover, multivalue), health checks with calculated/child checks, Resolver endpoints for hybrid DNS forwarding, DNSSEC signing.
- **Cloud DNS**: public/private zones, routing policies (weighted, geo, failover with health checks), DNS peering/forwarding to on-prem, DNSSEC; integrates with Service Directory for service discovery.
- **Azure DNS**: public/private zones, alias records to Azure resources; Traffic Manager adds DNS-based steering (priority, weighted, performance, geographic, subnet) with endpoint health probing.

Edge/global LB layer: Azure Front Door and Google Cloud global external Application Load Balancer are anycast — one IP, requests land at the nearest PoP and are proxied to healthy backends with per-request decisions. AWS equivalent pattern combines CloudFront (anycast CDN) with ALB origins, or Global Accelerator (anycast IPs for TCP/UDP to regional endpoints). Front Door/Cloud LB/Global Accelerator fail over in seconds without waiting for DNS TTLs; Traffic Manager/Route 53 failover is bounded by TTL plus resolver/client caching behaviour you do not control.

Private DNS is half the job: private hosted zones / private zones / Azure Private DNS zones resolve internal services and private endpoints; hybrid forwarding rules send on-prem domains to corporate resolvers and cloud domains back. Split-horizon (same name, different answers inside vs outside) must be deliberate and documented.

```
failover_time_dns ≈ health_check_interval × threshold + TTL + client_cache_slack
failover_time_anycast ≈ health_check_interval × threshold (seconds, no TTL term)
record_ttl_tradeoff: low TTL = faster steering, more query volume/cost and resolver load
```

Cost and observability round out the design: DNS query volume pricing rewards sensible TTLs and resolver caching; query logging (Route 53 Resolver query logs, Cloud DNS logging, Azure DNS analytics) feeds security detection for tunnelling and DGA domains. Synthetic monitoring should resolve and connect from user geographies, asserting the returned region and certificate, because steering bugs are invisible from inside the cloud. Change management for DNS deserves production-grade review — a bad record change is a self-inflicted global outage with TTL-delayed recovery.

## Worked example

Hypothetical global API in 3 regions, RTO under 60 seconds for regional loss. DNS-only design: health checks 10 s × 3 failures + TTL 60 s + misbehaving resolvers caching beyond TTL → realistic failover 2–5 minutes for some clients. Anycast design: Front Door / global LB / Global Accelerator health-probes origins every 5–10 s and shifts traffic per-request; existing connections break but new requests land in healthy regions within ~30 s. Decision: anycast edge for the API, DNS latency routing only for non-HTTP or region-pinned services, TTL 60 s on failover records, and synthetic probes from multiple geographies verifying the whole path — because health checks from one vantage point lie.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Authoritative DNS | Route 53 | Cloud DNS | Azure DNS |
| DNS steering | Routing policies + health checks | Routing policies | Traffic Manager |
| Anycast L7 | CloudFront + ALB | Global external ALB | Front Door |
| Anycast L4 | Global Accelerator | Global LB (TCP/SSL proxy) | Front Door / LB patterns |
| Hybrid DNS | Resolver endpoints/rules | Forwarding/peering zones | Private DNS Resolver |

## Failure modes & traps

TTL set to 300–3600 s on failover records; health checks probing a static page while the app is down; private endpoint DNS zones not linked to all VNets/VPCs; split-horizon drift between internal and external zones; geo-routing sending users to a region lacking their data residency; DNSSEC misconfiguration taking a domain offline; assuming clients honour TTLs (mobile SDKs and JVMs cache aggressively).

## Interview follow-ups

**Q: DNS failover vs anycast — when is DNS enough?** A: RTO in minutes, non-HTTP protocols, or cost-sensitive setups; anycast when RTO is seconds or per-request steering/WAF at edge is needed.

**Q: Active-active multi-region entry?** A: Anycast edge with latency-based backend selection and health gating; DNS latency routing as the coarser alternative; data layer must support the write pattern either way.

**Q: Private DNS for hybrid?** A: Conditional forwarding both directions, private zones linked to hub and spokes, resolver endpoints in hub with redundancy; test resolution from on-prem and each spoke.

**Q: Weighted routing for canary?** A: Works at DNS granularity with TTL caveats; prefer L7 weights (ALB/Front Door/Cloud LB) for precise percentages and instant rollback.

**Q: Protect DNS itself?** A: DNSSEC, registrar lock, separate account/subscription for zones, change auditing and alerting — DNS compromise is total traffic compromise.

## Cheat sheet

- Route 53 / Cloud DNS / Azure DNS + Traffic Manager for DNS steering.
- Anycast (Front Door, global LB, Global Accelerator/CloudFront) fails over in seconds; DNS in TTL-time.
- Health checks must exercise real dependencies, from multiple vantage points.
- Private DNS + hybrid forwarding is half the design; test from every network segment.
- Low TTL on failover records; never trust client caching behaviour.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
