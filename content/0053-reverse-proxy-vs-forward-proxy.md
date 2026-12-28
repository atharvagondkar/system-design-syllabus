---
title: Reverse proxy vs forward proxy
group: 3 · Load balancing & traffic
order: 53
---

# Reverse proxy vs forward proxy

## Definition

A forward proxy sits in front of clients, making requests on their behalf to arbitrary destinations — the classic corporate egress proxy, caching proxy, or VPN-like intermediary that clients explicitly configure. A reverse proxy sits in front of servers, receiving requests addressed to the service and forwarding them to backends the client never sees directly; load balancers, CDNs, and API gateways are specialised reverse proxies. The direction of representation is the whole distinction: forward proxies represent clients, reverse proxies represent servers.

## Intuition

A talent agent versus a theatre box office. The agent acts for the performer, negotiates with many venues, and venues see the agent. The box office acts for the theatre, faces all customers, and customers never deal with individual performers. Both are intermediaries translating between two sides, but who configures them, who trusts them, and what they can enforce are opposite — which is why confusing the two leads to broken trust assumptions in design discussions.

## Diagram

```text
Forward proxy (for clients):  Laptops --> Proxy --> Internet sites
   egress control, caching, anonymity; sites see proxy IP
Reverse proxy (for servers):  Clients --> Proxy --> Backend fleet
   TLS termination, LB, cache, WAF; clients see proxy only
```

## How it works / Formal theory

Forward proxy functions follow from representing clients: egress control (allowlist destinations, block categories), content filtering and DLP inspection, caching shared downloads, anonymisation (destination sees proxy IP), and authentication of users to the network. In cloud architectures, forward proxies appear as NAT gateways with egress allowlisting, preventing compromised workloads from exfiltrating data to arbitrary internet endpoints — a key security control. Explicit forward proxies require client configuration or PAC files; transparent proxies intercept traffic, which with TLS means either SNI-based filtering or full MITM with a trusted CA installed on clients, a significant trust decision.

Reverse proxy functions follow from representing servers: TLS termination, load balancing, caching, compression, request routing, WAF inspection, hiding backend topology and IPs, and absorbing connection churn so backends see pooled connections. NGINX, HAProxy, and Envoy commonly serve as reverse proxies; the same software can often act as a forward proxy with different configuration, which is a source of terminology confusion. Header semantics differ: reverse proxies set X-Forwarded-For/Host/Proto for backends and must strip client-supplied versions; forward proxies add Via/Forwarded headers identifying the chain.

Capacity and failure modes mirror the roles. A forward proxy fleet must handle aggregate egress bandwidth of its client population and becomes a privacy-sensitive log source (it sees every destination). A reverse proxy must handle inbound request rate and TLS handshake load, and its failure is user-visible downtime. Both can cache, but forward-proxy caches serve many clients fetching the same external content, while reverse-proxy caches serve many clients fetching the operator's own content — with correspondingly different invalidation control.

```text
forward: client ─▶ proxy ─▶ arbitrary internet (proxy represents client)
reverse: client ─▶ proxy ─▶ own backends      (proxy represents servers)
header rule: edge proxy strips + rewrites X-Forwarded-*; never trust inbound values
```

```text
Employees ─▶ forward proxy (egress policy, filtering) ─▶ internet
Users ─▶ reverse proxy (TLS, LB, cache, WAF) ─▶ app backends (hidden)
```

## Worked example

Hypothetical: a company runs 5,000 employee laptops and a public web service. The forward proxy sees aggregate egress of about 2 Gbps at peak; caching software updates and popular downloads at the proxy cuts external bandwidth by roughly 35%, and destination allowlisting plus logging gives security visibility. Separately, the web service's reverse proxies terminate 30,000 TLS connections/s at peak (with session resumption keeping CPU manageable), pool down to a few hundred backend connections, and cache static responses with a 90% hit ratio. When a backend IP leaks and attackers try to bypass the reverse proxy, firewall rules allowing only proxy-to-backend traffic keep WAF and rate-limit policy effective — the reverse proxy only protects what cannot be reached around it.

## Comparisons & trade-offs

| Dimension | Forward proxy | Reverse proxy |
|---|---|---|---|
| Represents | Clients | Servers |
| Configured by | Client organisation | Service operator |
| Destinations | Arbitrary internet | Own backends |
| Main functions | Egress control, filtering, anonymising | TLS, LB, cache, WAF, topology hiding |
| Client awareness | Explicit (config/PAC) or transparent | Client thinks proxy is the origin |
| Examples | Squid, corporate egress, NAT+allowlist | NGINX, Envoy, ALB, CDN edge |

## Failure modes & traps

- Trusting X-Forwarded-For sent by internet clients to a reverse proxy, letting attackers spoof IPs past allowlists and rate limits.
- Backends reachable directly, bypassing reverse-proxy WAF/auth policy entirely.
- Transparent TLS-intercepting forward proxies deployed without understanding the CA trust and privacy implications.
- Calling every intermediary a 'proxy' in a design doc without stating direction, so reviewers assume opposite trust models.
- Forward proxy as a single point of egress failure for an entire office or VPC; it needs the same HA treatment as any tier.

## Interview follow-ups

**Q: Is a CDN a forward or reverse proxy?**

Reverse: it represents the origin to clients, terminates their connections, and fetches from backends clients do not address directly.

**Q: Where do forward proxies appear in cloud design?**

Egress control for workloads: NAT plus allowlisting proxies so services can reach only approved external APIs, limiting exfiltration and SSRF blast radius.

**Q: Can one product do both?**

Yes — NGINX, Envoy, Squid and others can be configured either way. The role is defined by deployment and trust, not the binary.

**Q: How does a reverse proxy preserve client IP for backends?**

X-Forwarded-For/Forwarded headers set by the proxy after stripping inbound values, or PROXY protocol at L4. Backends must only trust these from known proxy addresses.

**Q: Forward proxy vs VPN?**

A VPN tunnels all IP traffic; a forward proxy handles application protocols (HTTP/HTTPS via CONNECT, SOCKS) and can inspect/filter per request. Proxies give policy granularity, VPNs give network reachability.

## Deep dive — derivations, edge cases and decision rules

### Mechanism and capacity derivation

The two proxy directions have different capacity equations because they aggregate different things. A reverse proxy aggregates many clients onto few backend connections. If clients arrive at rate $R$ with mean request latency $L$ as seen by the proxy, concurrent client connections are about $R \times L$ by Little's law, but backend connections need only cover concurrent *in-flight backend requests*, and keep-alive pooling means a backend connection serves many sequential requests. The pooling gain is roughly the ratio of client connection lifetime behaviour to backend reuse: thousands of mostly-idle client connections (mobile apps holding sockets open) collapse into hundreds of busy backend connections. The expensive reverse-proxy operation is TLS termination: handshakes per second, not requests per second, drive asymmetric-crypto CPU. With session resumption or TLS 1.3 PSK, most returning clients avoid the full handshake, so handshake rate is closer to new-client rate than request rate — measuring only requests/s badly underestimates CPU during a client-churn event such as a mobile app release forcing reconnects.

A forward proxy aggregates egress. Its bandwidth requirement is the client population's aggregate demand minus cache savings: if a fraction $h$ of bytes are served from the proxy cache (software updates, container images, popular downloads), external bandwidth is $(1-h)$ of demand, and the cache's value is concentrated in a small set of large, identical objects.

$$
B_{\text{external}} = (1-h) \times B_{\text{demand}}, \qquad L_{\text{client conn}} \approx R \times L
$$

Header trust follows a chain rule. `X-Forwarded-For` is a list appended by each hop; the trustworthy portion is the suffix added by proxies you control. If your edge is the first trusted hop, the real client is the entry your edge appended, and everything to its left is client-supplied fiction. Formally, with $k$ trusted proxies in front of the backend, the client address is the $(k)$-th entry from the right of the combined list (including the immediate peer), never the leftmost entry.

### Second worked example (hypothetical sensitivity analysis)

Hypothetical: 8,000 employees generate 3 Gbps of peak egress through a forward proxy. The top cached objects — OS updates and package registries — account for 45% of bytes with a 90% cache hit ratio on that slice, so external bandwidth falls by about $0.45 \times 0.9 \approx 40\%$, to roughly 1.8 Gbps. Sensitivity: if update traffic shifts to per-device encrypted delta downloads that the proxy cannot cache or even identify, $h$ collapses toward zero and the same headcount needs the full 3 Gbps plus headroom; the proxy's value was never generic "caching" but specific cacheable bulk. On the reverse side, hypothetical: a service takes 25,000 requests/s at 80 ms mean latency, so about 2,000 requests are in flight; with pooling, 2,000–3,000 backend connections suffice even though 60,000 client connections are open. If a deploy breaks keep-alive to backends, connection setup adds a TCP (and possibly TLS) handshake per request — 25,000 handshakes/s — and both proxy CPU and backend accept queues spike while request rate is unchanged. Connection reuse, in both directions, is the hidden variable in proxy capacity.

### Edge cases and failure analysis

Protocol upgrades and long-lived streams (WebSockets, gRPC streaming, HTTP/2 multiplexing) defeat per-request assumptions in both directions: a forward proxy must tunnel rather than inspect, and a reverse proxy must not apply request timeouts that kill healthy streams. HTTP/2 and HTTP/3 change where head-of-line blocking lives, so proxy choices made for HTTP/1.1 connection counts do not transfer directly. The PROXY protocol carries client address at L4 but is trivially spoofable if the backend port accepts it from anyone; it is safe only when the listener is reachable exclusively from the proxy. Forward proxies create SSRF-like risk in reverse: a workload that can be tricked into using the egress proxy as an open relay reaches internal metadata endpoints, so egress allowlists must exclude link-local and internal ranges explicitly.

### Decision rules and thresholds

- State direction and trust model in every design doc; "a proxy" without a direction is an unfinished sentence.
- Size reverse proxies on handshakes/s and concurrent connections, forward proxies on egress bytes after measured cache savings — not on request rate alone.
- Backends accept traffic only from proxy addresses, and parse forwarded headers counting trusted hops from the right.
- Egress allowlists deny private/link-local destinations by default; exceptions are named, owned, and reviewed.
- Treat a TLS-intercepting forward proxy's CA as a tier-0 secret with hardware-backed storage and audited use.

### Sources

- [RFC 9110: HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110.html)
- [NGINX Admin Guide: Reverse Proxy](https://docs.nginx.com/nginx/admin-guide/web-server/reverse-proxy/)

## Cheat sheet

- Forward = represents clients, egress policy/filtering; reverse = represents servers, TLS/LB/cache/WAF.
- Same software can do both; deployment and trust define the role.
- Strip and rewrite X-Forwarded-* at the edge; lock backends to proxy-only access.
- CDNs, gateways, L7 balancers are specialised reverse proxies.
- Cloud egress allowlisting via forward proxy is a core security control.
