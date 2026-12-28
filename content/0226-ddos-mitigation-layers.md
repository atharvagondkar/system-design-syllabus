---
title: DDoS mitigation layers
group: 11 · Security & privacy
order: 226
---
# DDoS mitigation layers

## Definition

Distributed denial-of-service mitigation defends availability against floods of traffic or requests intended to exhaust bandwidth, connection capacity, or application resources. Attacks layer by type: volumetric floods saturate links (UDP amplification, botnets), protocol attacks exhaust connection state (SYN floods), and application-layer attacks mimic legitimate requests against expensive endpoints. Defence is correspondingly layered — anycast absorption and scrubbing at the edge, CDN caching, rate limiting, WAF rules, and origin shielding — because no single control survives every attack shape, and the origin must never be directly reachable around the defences.

## Intuition

DDoS is an economics contest: attackers rent botnet capacity cheaply, defenders must absorb or discard it cheaper still. The winning moves happen far from your servers — traffic scrubbed at a global edge with terabits of capacity never reaches your link — and in making legitimate work cheap to serve from cache while expensive work requires authentication. A defence that only engages at the origin has already lost the bandwidth battle on the way there.

## Diagram

```
[Attack traffic] --> [Anycast edge / scrubbing] --> [CDN cache]
                          --> [WAF + rate limits] --> [Shielded origin]
```

## How it works / Formal theory

Volumetric defence relies on scale: anycast networks spread attack traffic across global points of presence, scrubbing centres filter malicious patterns, and upstream providers null-route or rate-limit attack prefixes. Cloud shield services (AWS Shield, Cloudflare, Akamai, GCP Cloud Armor) productise this. Protocol defences include SYN cookies, connection rate limits, and state-table sizing. Application-layer defence is the subtle layer: requests look legitimate, so controls use behaviour — rate limits per IP/account, bot fingerprinting, CAPTCHA challenges, WAF rules on attack signatures, and caching so repeated requests never reach origin compute.

```
attack classes: volumetric (bps) · protocol (pps/state) · application (rps on costly endpoints)
defence order: anycast/scrubbing → CDN cache → WAF/rate-limit → origin (shielded, allowlisted)
origin protection: only CDN/edge IPs may connect; origin IP never public
```

Origin shielding is the discipline that makes edge defence real: if attackers learn the origin IP — from DNS history, certificate logs, or error messages — they bypass the CDN entirely, so origin firewalls allowlist edge ranges and the origin hostname stays unguessable and unpublished. Autoscaling helps application-layer surges but is a cost-amplification risk under attack; scaling caps and budget alarms prevent the defence from becoming the bill. Graceful degradation tiers shed expensive features during attacks, preserving core journeys.

Preparation is procedural: runbooks with provider escalation contacts, pre-agreed traffic-shedding priorities, attack dashboards distinguishing attack from legitimate viral load, and post-attack review of what the filters missed. Ransom DDoS and extortion add law-enforcement and communications dimensions beyond engineering.

## Worked example

Hypothetical: a retailer faces a 400 Gbps UDP amplification flood during a sale — far beyond its 10 Gbps origin links, so any origin-side defence is irrelevant. Anycast edge absorption spreads the flood across global PoPs, scrubbing drops amplification patterns, and legitimate shoppers see only slight latency. Simultaneously, an application-layer attack hammers the search endpoint at 50,000 rps from residential proxies; CDN caching of popular searches, per-IP rate limits, and a WAF rule challenge suspicious fingerprints, while origin shielding ensures direct-to-origin attempts are refused. The sale proceeds; the attack's cost was absorbed by edge scale bought in advance, which is the entire strategy.

Attack economics should inform where money goes: always-on edge protection for public surfaces, on-demand scrubbing for less exposed assets, and insurance-like capacity contracts sized to plausible attack volumes rather than record-breaking headlines. Legitimate-traffic protection during mitigation — allowlisting known partner ranges, prioritising authenticated users, shedding anonymous expensive work first — keeps revenue flowing while filters converge. Post-attack, filter rules that were improvised under fire need review, because emergency blocks left in place become next quarter's mysterious customer complaints.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Anycast + scrubbing edge | Absorbs volumetric floods at global scale before your links | Cost; dependence on provider; traffic hairpins through edge |
| CDN caching + origin shielding | Legitimate load served from cache; origin unreachable directly | Cache-busting attacks need WAF/rate-limit layers behind it |
| WAF + rate limiting + bot defence | Handles application-layer mimicry behaviourally | False positives hurt real users; rules need tuning under fire |
| Autoscaling alone | Absorbs modest surges without new vendors | Cost amplification under attack; volumetric floods saturate links first |

## Failure modes & traps

- Origin IP publicly discoverable, letting attackers bypass every edge defence and hit servers directly.
- Defence sized at the origin for volumetric attacks that saturate upstream links before reaching it.
- Autoscaling without caps during an attack, converting a DDoS into a self-funded denial of wallet.
- Rate limits that punish legitimate flash crowds identically to attacks, with no challenge-based differentiation.
- No runbook or provider escalation path, improvising contacts and priorities mid-attack.
- Expensive unauthenticated endpoints (search, export, report generation) exposed without caching or limits.

## Interview follow-ups

**Q1. Why must volumetric defence live at the edge?** The flood saturates your links before reaching origin servers; only anycast-scale absorption and scrubbing upstream can discard it.

**Q2. What is origin shielding?** Origin accepts connections only from CDN/edge ranges and its address stays unpublished, so attackers cannot bypass edge defences.

**Q3. How do you fight application-layer attacks?** Behavioural controls: caching, rate limits, bot fingerprinting, challenges, WAF rules — requests mimic users, so volume alone does not identify them.

**Q4. Why cap autoscaling during attacks?** Unbounded scaling lets attackers spend your money; caps plus degradation tiers bound cost while protecting core journeys.

## Deep dive — derivations, edge cases and decision rules

**Amplification and absorption arithmetic.** Volumetric attacks are leverage: a small spoofed request triggers a large response to the victim. Amplification factor $A = \frac{\text{response bytes}}{\text{request bytes}}$ for DNS/NTP/memcached-style reflectors ranges from tens to tens of thousands, so attacker bandwidth needed is $\frac{\text{target flood}}{A}$; a 400 Gbps flood at $A = 50$ needs only 8 Gbps of attacker traffic. Defence capacity must therefore be compared against the amplified number, which only anycast edges possess. Application-layer defence obeys cache arithmetic: if origin capacity is $C$ requests/second, attack plus legitimate load is $L$, and cache hit ratio is $h$, origin sees $(1-h)L$, so survival requires:

$$(1-h) \cdot L \le C \qquad \Longleftrightarrow \qquad h \ge 1 - \frac{C}{L}$$

If $L = 500{,}000$ rps and $C = 20{,}000$ rps, the required hit ratio is 96% — achievable for static assets, fantasy for personalised search, which is why expensive uncacheable endpoints need authentication, rate limits, or challenge gates to shrink $L$ itself. Protocol attacks exhaust state instead: a SYN backlog of size $B$ with half-open timeout $t$ absorbs at most $B/t$ SYNs/second before legitimate connections are dropped; SYN cookies remove the state term entirely, converting the bound into CPU per packet, a far larger number. Each layer's equation identifies its own scarce resource — bits, state, or compute — and a defence that protects the wrong resource loses while its dashboards look green.

**Second example (hypothetical).** A hypothetical ticketing platform expects a legitimate on-sale surge of 120,000 rps and simultaneously faces a 90 Gbps UDP flood plus 60,000 rps of bot requests to seat-map endpoints. Its origin handles 25,000 rps; CDN caching of event pages at 92% hit ratio reduces legitimate origin load to about 9,600 rps. Bot traffic targets uncacheable seat maps with randomised query strings, so WAF fingerprint challenges must discard at least $1 - \frac{25{,}000 - 9{,}600}{60{,}000} \approx 74\%$ of it to keep origin within capacity. Sensitivity check: if cache hit ratio halves in effectiveness terms — say hit ratio falls to 84% — legitimate origin load doubles to about 19,200 rps, leaving room for under 6,000 bot rps and requiring 90% bot discard; small hit-ratio losses consume the entire safety margin. Doubling origin capacity to 50,000 rps, conversely, relaxes the required bot-discard rate to about 33%, showing capacity and filtering substitute for each other at a computable exchange rate.

**Edge cases beyond the usual list.** DNS water-torture attacks flood authoritative servers with random subdomain queries that bypass caches by construction. TLS handshake floods burn asymmetric-crypto CPU before any HTTP-layer defence sees a request, requiring handshake rate limits at the edge. HTTP/2 rapid-reset style attacks exploit stream-cancellation churn to exhaust server work per connection. Cache-busting via random query strings or headers defeats CDN shielding unless cache keys normalise them away. Scrubbing-centre diversion via BGP can add latency or break allowlisted partner traffic if prefixes are announced carelessly. Emergency WAF rules left in place after an attack become silent revenue loss, and attack traffic that mimics a genuine flash crowd forces the hardest call: distinguishing fans from bots when both arrive at once.

**Decision rules.** If attack volume can exceed your link capacity, then buy anycast edge absorption in advance, because no origin configuration survives a saturated link. If an endpoint is expensive and uncacheable, then gate it with authentication, quotas, or challenges, because the cache equation cannot save it. If the origin address is discoverable, then fix shielding before tuning WAF rules, because bypass makes every other layer optional for the attacker. If autoscaling is part of the defence, then cap spend and predefine degradation tiers, because unbounded scaling converts denial of service into denial of wallet.

### Sources
- [AWS Shield and WAF developer guide](https://docs.aws.amazon.com/waf/latest/developerguide/shield-chapter.html)
- [Cloudflare: what is a DDoS attack](https://www.cloudflare.com/learning/ddos/what-is-a-ddos-attack/)

## Cheat sheet

- Layers: anycast/scrubbing → CDN cache → WAF/rate-limit → shielded origin.
- Volumetric (bps), protocol (state), application (costly rps) need different controls.
- Origin allowlists edge IPs only; origin address never public.
- Cache aggressively; expensive endpoints need auth, limits, challenges.
- Cap autoscaling spend; pre-plan shedding priorities and escalation.
