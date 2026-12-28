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

## Deep dive — derivations, edge cases and decision rules

A second steering problem is a consumer app with $80$ million daily users whose API hostname is resolved through carrier-grade NAT and mobile SDKs that cache aggressively. DNS query volume and failover behaviour both depart from textbook values. If each active device resolves the API name once per session and sessions average $25$ minutes, steady query rate is modest; but lowering TTL from $300$ s to $30$ s multiplies authoritative query volume roughly tenfold for resolvers that honour TTL, while barely affecting clients that cache for the process lifetime.

Effective failover can be modelled as a mixture of client classes:

$$F(t)=w_{\text{anycast}}\cdot 1+w_{\text{dns}}\left(1-e^{-t/\tau}\right),\qquad \tau\approx \text{TTL}+\text{cache slack}$$

Suppose $70\%$ of traffic enters through an anycast edge that shifts within $30$ seconds, while $30\%$ uses DNS steering with effective $\tau=240$ seconds. After $60$ seconds, shifted traffic is about $0.7+0.3(1-e^{-0.25})\approx0.766$, so nearly a quarter of load still targets the failed region. After $5$ minutes it reaches roughly $0.91$. Sensitivity to the DNS share is the point: halving DNS-steered traffic to $15\%$ improves one-minute failover to about $88\%$ without touching TTLs. Migrating clients to anycast endpoints, or embedding multiple endpoints in the app with client-side retry, buys more recovery than aggressive TTL tuning.

Weighted DNS canary has a statistical flaw at small percentages. Sending $1\%$ of DNS answers to a canary region does not deliver $1\%$ of traffic if a few large resolvers cache the canary answer and serve millions of users; variance across resolvers makes exposure lumpy. L7 traffic splitting at an anycast edge weights requests, not resolvers, and can be rolled back instantly. Geo-steering has a correctness edge too: users travelling, VPN exits and carrier NAT can place apparent location far from actual location, and data-residency rules may forbid serving them from the nearest region anyway. Steering policy must encode residency as a hard constraint before latency optimisation.

Health-check design determines whether steering helps or harms. Probing a static health page while the database is down keeps traffic flowing to a broken region; probing deep dependencies from every region can cause correlated withdrawal when a shared dependency fails, removing all endpoints simultaneously. The safer pattern is shallow local health for steering, deep checks for alerting, and a minimum-healthy-endpoints floor so automation cannot steer traffic to nowhere.

Rules: if recovery objective is under two minutes, then put the entry point behind anycast rather than DNS alone. If canary exposure must be precise, then split at L7 instead of by DNS weight. If resolver concentration makes DNS weights lumpy, then measure actual traffic share per region before trusting configured weights. If residency restricts regions, then filter eligible endpoints before latency ranking. If health checks can withdraw every endpoint, then enforce a floor and alarm instead of completing the withdrawal.

DNS data itself is a security signal worth retaining. Query logs reveal tunnelling, newly registered domains and clients resolving names they should never touch, but volume at consumer scale forces sampling and retention decisions. If authoritative queries run at $50{,}000$/s, full logging is about $4.3$ billion records daily; sampling $1\%$ still supports trend detection while targeted logging for sensitive zones preserves forensic detail. Decide retention with the security team before an incident, because the absence of query history is discovered exactly when it is needed. Steering design and observability design are the same project viewed from opposite ends.

Client-side endpoint selection is the final lever when platform steering is insufficient. Shipping the app with two regional endpoints, health-aware retry and jittered backoff lets devices abandon a failed region in seconds, independent of DNS. The risk is retry amplification: if $80$ million devices retry simultaneously against the surviving region, they can overwhelm it. Cap retries, add exponential backoff with full jitter, and shed non-critical requests client-side during incidents. Coordinate client behaviour with server capacity planning, because the two multiply.

### Sources
- [What is Amazon Route 53](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/Welcome.html)
- [Azure Front Door overview](https://learn.microsoft.com/en-us/azure/frontdoor/front-door-overview)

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
