---
title: Anycast and global traffic management (GSLB)
group: 3 · Load balancing & traffic
order: 48
---

# Anycast and global traffic management (GSLB)

## Definition

Anycast advertises the same IP address from many locations via BGP, so internet routing delivers each client to a nearby (in BGP terms) point of presence, and traffic shifts automatically when a site withdraws its announcement. Global server load balancing (GSLB) instead steers clients at the DNS layer, returning different A/AAAA records based on client location, site health, load, or policy. Both solve the same problem — send each user to a good site among many — at different layers, with different failover speeds and different blindnesses.

## Intuition

Anycast is like having the same phone number ring whichever office is closest to the caller: the network decides, instantly, without asking the caller. DNS-based GSLB is a receptionist who looks at where you are calling from and reads you a specific office's number; you might cache that number, share it, or be mislocated because your call came through a distant switchboard. Anycast reacts at routing speed but knows nothing about your application; DNS knows application health but is hostage to caching and resolver location.

## Diagram

```text
Anycast: same IP announced via BGP from many PoPs
  User --> nearest PoP (routing decides); withdraw = failover
GSLB:    DNS returns site IP by health/latency/geo policy
  User --> resolver --> site A or B; failover bounded by TTL
```

## How it works / Formal theory

Anycast mechanics: each PoP announces the same prefix via BGP (a /24 is the smallest IPv4 prefix commonly accepted in global routing); routers pick paths by AS-path length and policy, which correlates with, but does not guarantee, geographic or latency proximity. Failover is withdrawal of the announcement, converging in seconds to minutes depending on BGP propagation. The catch is flow stability: if routing shifts mid-connection, TCP packets arrive at a different PoP that has no connection state and resets them. This is why anycast is safest for UDP (DNS, QUIC with connection migration) and for TCP only where PoPs are stateful-aware or shifts are rare — though in practice large CDNs run TCP anycast successfully because BGP paths are usually stable over a connection's life. DDoS absorption is a major benefit: attack traffic spreads across all PoPs announcing the prefix rather than concentrating on one site.

GSLB mechanics: authoritative DNS returns site IPs chosen by health checks, latency measurements (often via EDNS Client Subnet to locate the real client behind a resolver), load, or weighted policy. Failover speed is bounded by TTL: with a 60 s TTL, clients and resolvers may keep using a dead site for up to a minute, and some resolvers ignore TTLs entirely. The compensating strength is application awareness — GSLB can drain a site for maintenance, send 5% of traffic to a new region, or route by data-residency rules, none of which BGP can express. Latency-based routing (Route 53 latency records, Cloud DNS policies) uses measured inter-region latency tables rather than pure geography.

Real architectures layer them: anycast to the nearest edge PoP, then L7 routing within the provider's backbone to the right region; or GSLB for region selection with anycast inside each region. Capacity planning must assume failover shifts: if one of three regions dies, survivors each absorb roughly 1.5× load, so running regions above ~65% utilisation makes regional failover a cascading outage.

```text
failover_time_anycast ≈ BGP convergence (seconds-minutes)
failover_time_dns >= TTL (plus resolver misbehaviour)
survivor_load_after_region_loss = total / (regions - 1)
```

```text
User ──▶ anycast IP 203.0.113.10 ──BGP──▶ nearest PoP (of 50 announcing it)
User ──DNS query──▶ GSLB ──▶ returns region IP by health/latency/policy (TTL 60s)
```

## Worked example

Hypothetical: a service runs in 3 regions, each handling 10,000 requests/s at 60% utilisation, fronted by DNS GSLB with 60 s TTL. One region fails hard. Health checks detect it in 20 s and DNS stops returning it, but cached records keep sending roughly a third of new clients to the dead region for up to another 40 s, producing a minute of elevated errors for those users. The two surviving regions rise to 15,000 requests/s each — 90% utilisation — where queueing delay explodes; had regions run at 80% before the failure, survivors would need 120% and would shed load or fall over. The design fixes are lower TTLs (30 s, accepting more DNS query load), anycast or client-side retry to another region, and a utilisation ceiling derived from the failover arithmetic, not from steady-state cost alone.

## Comparisons & trade-offs

| Dimension | Anycast (BGP) | GSLB (DNS) |
|---|---|---|
| Decision maker | Internet routing | Authoritative DNS policy |
| Failover speed | Seconds–minutes, automatic | TTL-bound, resolver-dependent |
| App awareness | None | Health, load, weights, residency |
| Flow stability risk | Mid-connection PoP shift resets TCP | None once resolved |
| Client location accuracy | Actual source network | Resolver location unless ECS used |
| DDoS behaviour | Spreads attack across PoPs | Concentrates on returned IPs |
| Typical users | CDNs, DNS root, edge tiers | Multi-region apps, DR steering |

## Failure modes & traps

- Assuming BGP 'nearest' means lowest latency; AS-path policy can send users to a far PoP, so measure real user latency per PoP.
- Long DNS TTLs (300 s+) on failover records, then expecting minute-scale regional failover.
- Running regions so hot that absorbing a failed peer's traffic cascades the outage.
- Anycast TCP without considering mid-flow shifts during BGP events; use connection migration (QUIC) or accept resets with client retry.
- GSLB health checks that only test the front door while the region's data tier is down, steering users into a broken site.

## Interview follow-ups

**Q: Anycast or DNS for multi-region failover?**

Anycast for edge/UDP and DDoS spread with routing-speed failover; DNS when you need policy, weights, residency, or application health. Many systems use anycast to reach an edge that then routes intelligently.

**Q: Why do users still hit a dead region after DNS failover?**

Cached records at resolvers and clients until TTL expiry, plus resolvers that clamp or ignore TTLs. Lower TTLs help but cannot eliminate it; client retry to an alternate endpoint covers the gap.

**Q: How does EDNS Client Subnet help GSLB?**

It passes a truncated client IP prefix through the resolver so authoritative DNS can locate the user rather than the resolver, fixing misrouting when users use distant public resolvers — at some privacy cost.

**Q: What utilisation ceiling does regional failover impose?**

With r equal regions, survivors must absorb r/(r−1) load; for 3 regions that is 1.5×, so steady utilisation should stay below about 65% if failover must be seamless.

**Q: Can anycast do weighted traffic shifting for a launch?**

Poorly — BGP announcements are coarse (prepends, communities) and provider-dependent. Use DNS weights or L7 routing for controlled percentage shifts, anycast for reachability.

## Deep dive — derivations, edge cases and decision rules

Anycast and DNS steering differ in where the decision is cached. Anycast makes the decision in the routing system: each PoP announces the same prefix, and BGP path selection — local preference, AS-path length, and provider policy — picks one announcement per source network. That decision is re-evaluated continuously, so withdrawal of a sick PoP's announcement shifts traffic as routes reconverge, with no client cooperation. DNS steering makes the decision in a resolver cache: the authoritative answer is reused until its TTL expires, so failover speed is bounded below by remaining TTL across thousands of independent caches, some of which clamp or ignore TTLs. Formally, anycast failover time is a routing-convergence quantity, while DNS failover time is a cache-expiry quantity, and the two have very different tails.

$$T_{anycast} \approx T_{BGP\ converge}, \qquad T_{DNS} \ge \text{remaining TTL} + T_{health\ detect}$$

Capacity planning for either mechanism is governed by survivor arithmetic. With $r$ equal sites each at utilisation $u$, losing one site raises survivor utilisation to $u \cdot r/(r-1)$ if traffic redistributes evenly. The redistribution is rarely even: anycast catchment areas shift according to topology, so the nearest surviving PoP may absorb far more than its equal share, and DNS weights approximate rather than guarantee proportions because resolver populations are lumpy. A single large resolver can represent a substantial fraction of users, making DNS-based shifting coarse-grained. The safe utilisation ceiling is therefore set by the worst plausible catchment shift, not by the equal-share formula alone.

**Hypothetical sensitivity analysis.** Suppose four regions run at 62% utilisation behind DNS steering with a 60-second TTL. Losing one region raises equal-share survivor utilisation to about $62\% \times 4/3 \approx 83\%$, already in the range where queueing delay climbs steeply. If catchment lumpiness sends 40% of the failed region's traffic to one survivor instead of a third, that survivor reaches roughly $62\% + 0.4 \times 62\% \approx 87\%$ before retries. Sensitivity to TTL is linear in user impact: at 30,000 requests per second into the failed region, each extra 30 seconds of stale DNS answers misdirects up to 900,000 requests, mitigated only by client retry to an alternate endpoint. Cutting TTL from 300 to 30 seconds reduces that exposure tenfold while increasing authoritative query load roughly tenfold, which is usually cheap relative to the incident cost. Anycast sensitivity is different: failover is fast, but a mid-connection catchment shift resets TCP flows, so the cost appears as reconnect load proportional to active connections rather than as misdirected new requests.

Edge cases include BGP policy sending users to a topologically near but geographically distant PoP, route leaks or hijacks diverting an anycast prefix, and health-based withdrawal flapping, which repeatedly shifts catchments and resets connections. DNS steering fails differently: EDNS Client Subnet may be absent, so the authoritative server locates the resolver rather than the user; split-horizon and corporate resolvers add further distortion; and health checks that test only the front door keep steering users into a region whose data tier is down. Data-residency and compliance constraints can forbid the nearest site entirely, which BGP cannot express and DNS policy can.

Decision rules: use anycast for reachability, DDoS dispersion, and UDP or migration-capable protocols at the edge; use DNS or client-side steering where policy, weights, residency, or application health must influence placement; layer them when both needs exist. Set failover TTLs from an explicit misdirected-request budget, and keep steady-state regional utilisation below the survivor ceiling implied by $r/(r-1)$ with margin for catchment lumpiness. Rehearse site withdrawal and measure actual traffic redistribution per site, because the observed catchment matrix, not the intended one, determines whether failover is survivable.

### Sources

- [RFC 4786: Operation of Anycast Services](https://www.rfc-editor.org/rfc/rfc4786)
- [Amazon Route 53 routing policies](https://docs.aws.amazon.com/Route53/latest/DeveloperGuide/routing-policy.html)

## Cheat sheet

- Anycast: same IP everywhere, BGP picks PoP; fast failover, no app awareness.
- GSLB: DNS policy steering; app-aware but TTL-bound failover.
- Mid-flow BGP shifts reset TCP; UDP/QUIC tolerate anycast best.
- Failover capacity: survivors absorb r/(r−1); cap steady utilisation accordingly.
- Layer them: anycast edge → intelligent routing → region.
