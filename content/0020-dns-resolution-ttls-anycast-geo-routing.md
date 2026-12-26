---
title: DNS: resolution, TTLs, anycast, geo-routing
group: 2 · Fundamentals
order: 20
---
# DNS: resolution, TTLs, anycast, geo-routing

> 2.1 Networking & protocols · Priority P1

## Definition

The Domain Name System maps names to records — A/AAAA (IP addresses), CNAME (alias), MX, TXT, SRV — through a hierarchy of root, TLD and authoritative servers, with recursive resolvers caching answers for a time-to-live (TTL). Beyond naming, DNS is a traffic-steering layer: anycast routing, geo/latency-based answers and health-checked failover make it the first load balancer every request meets.

## Intuition

DNS sits in front of everything, so its properties bound your design: caching makes it fast but stale; TTLs trade freshness against load and failover speed; resolver behaviour (often the ISP's or a public resolver, not the user's location) can mislead geo-routing. Treating DNS as mere plumbing misses both a powerful global-traffic tool and a classic outage source.

## Diagram

```text
Client --> Recursive resolver --cache hit--> IP answer
                | miss
                v
           Root -> TLD -> Authoritative DNS
                              |
              +---------------+---------------+
              v               v               v
          Geo/anycast     Health-aware    TTL bounds
          nearest PoP     failover        staleness
```

## How it works / Formal theory

Resolution path for `api.example.com`:

```text
client -> stub resolver -> recursive resolver (cache check)
  miss -> root (.) -> TLD (.com) -> authoritative (example.com)
  answer cached at each layer for TTL seconds
```

TTL trade-off quantified: with TTL 300 s, a record change takes up to 5 minutes to propagate to compliant caches (some resolvers clamp or ignore TTLs, extending this). Query load on authoritative servers scales as `clients / TTL`; TTL 60 s with 10M clients behind shared resolvers is manageable, TTL 5 s invites load and still does not guarantee fast failover because of non-compliant caching and client-side pinning.

Steering mechanisms:

```text
Round-robin A records     crude balancing; no health awareness
Weighted/latency routing  resolver location -> nearest healthy region
Geo-routing               answer by resolver/client-subnet geography
Anycast                   same IP announced from many sites; BGP routes
                          each client to a topologically near instance
Health-checked failover   withdraw record/IP when endpoint unhealthy
```

Anycast suits stateless UDP/TCP edge services (DNS itself, CDN ingress): failover is routing convergence, seconds to minutes, but a route change mid-TCP-connection can break it, so anycast usually fronts connection-terminating edges. EDNS Client Subnet lets resolvers pass a truncated client IP so geo answers reflect the user, not the resolver — with privacy trade-offs.

DNS also carries service discovery (SRV), email authentication (SPF/DKIM/DMARC in TXT), certificate validation (CAA records) and increasingly HTTPS/SVCB records advertising HTTP/3 and connection parameters.

## Worked example (hypothetical)

Hypothetical global API in three regions (us, eu, apac), latency-based routing, TTL 60 s. A user in Frankfurt queries via a resolver that supports client-subnet: authoritative DNS returns the eu endpoint (RTT ~15 ms vs ~90 ms to us). Region eu fails health checks: records withdrawn, new resolutions return us within ~60 s plus resolver slack; existing connections die and clients reconnect to the new answer. Design consequences: failover RTO via DNS is minutes, not seconds — acceptable for region loss, too slow for AZ loss, which is handled by load balancers inside the region. Lowering TTL to 10 s pre-emptively before a planned migration, then raising it after, is the standard manoeuvre.

```text
user -> resolver -> authoritative DNS (latency/geo/health aware)
                        |-> eu endpoint (healthy, nearest)
                        |-> us endpoint (failover)
client -> regional LB -> service fleet
```

Capacity note (hypothetical): 100M daily users, average 20 resolutions/day after caching ≈ 23k queries/s to authoritative infrastructure — anycast DNS providers absorb this trivially; self-hosting authoritative DNS is rarely justified.

## Comparisons & trade-offs

| Mechanism | Failover speed | Precision | Caveat |
|---|---|---|---|
| DNS geo/latency routing | TTL-bound, ~minutes | Resolver-level | Resolver location ≠ user |
| Anycast IP | BGP convergence | Topological | TCP mid-flow route changes |
| Global LB (L7) | Seconds | Per-request | Cost, extra hop |
| Client-side endpoint list | App-controlled | Exact | Old clients, update lag |

## Failure modes & traps

- **TTL too high before migration**: hours of stale answers; lower TTL days ahead.
- **TTL near zero for failover**: resolver non-compliance and query load; failover still not instant.
- **CNAME at zone apex**: not allowed traditionally; use ALIAS/ANAME provider features.
- **Geo-routing by resolver IP**: users behind distant resolvers/VPNs land in wrong region.
- **DNS as single point of failure**: provider outage takes every service down; multi-provider DNS for critical names.

## Interview follow-ups

**Q: How fast can DNS failover really be?**
A: TTL plus resolver slack — plan minutes. Sub-minute failover needs anycast or L7 global balancing.

**Q: Why anycast for CDN/DNS but not databases?**
A: Stateless edge tolerates route changes; stateful connections and consistency need pinned endpoints.

**Q: TTL choice for a normal API record?**
A: 60–300 s balances propagation, load and failover; lower temporarily around migrations.

**Q: How does DNS help DDoS resilience?**
A: Anycast spreads attack traffic across sites; provider scrubbing; DNS itself must be over-provisioned.

**Q: Client caches DNS forever (JVM default historically)?**
A: Set cache TTLs in runtimes; otherwise failover never reaches long-lived services.

## Deeper mechanics

DNS security and correctness details round out the picture. DNSSEC signs records so resolvers can verify authenticity, protecting against cache-poisoning redirection, at the cost of larger responses and key-management complexity; adoption is partial, so it complements rather than replaces TLS certificate validation. Negative caching matters operationally: NXDOMAIN answers are cached for the SOA negative TTL, so a record created moments after a failed lookup may remain invisible until that cache expires — a classic "I added the record but it does not resolve" incident. Wildcard records simplify subdomain fleets but can mask typos and complicate certificate issuance. For internal service discovery, DNS-based approaches (headless services, SRV records) are simple but inherit TTL staleness during deploys and scaling events; client-side load balancing with a real registry reacts faster. Choosing between them is again a freshness-versus-simplicity trade, and stating the expected staleness window makes the choice defensible either way in an interview.

## Cheat sheet

- Resolution: stub → recursive (cached) → root → TLD → authoritative.
- TTL trades freshness/failover speed vs query load; plan minutes for DNS failover.
- Anycast: one IP, many sites, BGP picks near; best for stateless edge.
- Geo answers key on resolver/client-subnet, not true user location.
- Lower TTL before migrations; multi-provider DNS for critical names.
