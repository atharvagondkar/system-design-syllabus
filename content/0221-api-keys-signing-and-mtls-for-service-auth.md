---
title: API keys, signing and mTLS for service auth
group: 11 · Security & privacy
order: 221
---
# API keys, signing and mTLS for service auth

## Definition

Service authentication proves a calling workload's identity to another service, distinct from end-user authentication. API keys are shared secrets identifying a client; request signing (HMAC over method, path, timestamp, body hash) proves possession of a secret without sending it and binds the signature to the specific request; mutual TLS (mTLS) authenticates both ends with X.509 certificates at the transport layer, giving strong workload identity that service meshes can automate. Choice depends on threat model, operational maturity, and whether requests pass through intermediaries that terminate TLS.

## Intuition

An API key is a password taped to every request — simple, and anyone who copies it becomes you. Signing is showing you know the password by answering a challenge tied to this exact request, so a captured signature cannot be replayed on a different one. mTLS is both parties showing passports before speaking, with identity baked into the connection. The progression is about what a stolen artefact buys an attacker: everything, one request, or nothing without the private key.

## Diagram

```
API key:  [Client] --key in header over TLS--> [API: hash lookup]
Signing:  [Client] --HMAC signature of request--> [API: verify]
mTLS:     [Service] <==certificates both ways==> [Service]
```

## How it works / Formal theory

API keys suit developer ecosystems: easy issuance, per-key rate limits and quotas, revocation by deletion. They must be high-entropy, stored hashed server-side, transmitted only over TLS in headers (never URLs, which leak into logs), scoped to least privilege, and rotatable with overlap. Keys identify the client application, not the user; user context rides separately.

Signing schemes (AWS SigV4 is the canonical example) canonicalise the request, hash the body, and HMAC with a secret-derived key including timestamp and nonce; servers verify within a clock-skew window (often 5 minutes) and reject replays. This survives TLS-terminating proxies and proves request integrity, at the cost of canonicalisation complexity that breaks clients subtly.

```
HMAC signature = HMAC(secret, method + path + timestamp + body_hash)
mTLS: both peers present certs; identity = SPIFFE ID / SAN; short-lived certs, auto-rotated
key hygiene: hash at rest, scope narrowly, rotate with overlap, alert on anomalies
```

mTLS with workload identity frameworks (SPIFFE/SPIRE, service meshes like Istio/Linkerd) issues short-lived certificates automatically, making strong identity the default inside a platform; authorisation policies then key off the verified service identity. Certificate lifecycle automation is the prerequisite — manual cert management at scale guarantees expiry outages. Defence in depth layers them: mTLS for transport identity, signed tokens or scopes for authorisation, and network policies limiting which services may talk at all.

## Worked example

Hypothetical: a payments platform exposes partner APIs. Partners authenticate with API keys for identification and rate limiting, plus HMAC signing with timestamps so a leaked log line cannot be replayed to move money. Internally, microservices use mesh-managed mTLS with SPIFFE identities; the ledger service accepts calls only from the payments service identity, regardless of network position. When a partner key leaks in a public repository, scoped permissions limit damage to read-only balance checks, anomaly alerts fire on new source IPs, and rotation with overlap revokes the leaked key without downtime. Each mechanism covers the others' weaknesses.

Credential lifecycle operations decide real-world strength: issuance with approval and ownership records, inventory that answers 'what keys exist and who owns them', usage telemetry that finds dormant credentials for revocation, and expiry defaults that force periodic re-justification. Workload identity attestation — proving a service runs the expected code on expected infrastructure, as SPIFFE and cloud workload identity do — moves trust from possessed secrets toward verified platform facts. The direction of travel is fewer, shorter-lived, automatically managed credentials everywhere.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| API keys | Simple, per-client quotas/revocation, developer-friendly | Bearer secret: theft equals impersonation; no request integrity |
| HMAC request signing | Secret never sent; binds signature to request; replay window | Canonicalisation complexity; clock skew handling; key management |
| mTLS + workload identity | Strong mutual identity; mesh automation; policy by service | PKI/cert lifecycle must be automated; TLS-terminating hops break it |
| IP allowlisting alone | Trivial to configure | Weak identity; brittle with cloud egress; spoofing inside networks |

## Failure modes & traps

- API keys in URLs, landing in logs, proxies, and browser history as durable credentials.
- Keys stored plaintext server-side, so one database leak compromises every client.
- Signing without timestamp/nonce, allowing captured requests to be replayed indefinitely.
- mTLS certificates managed manually until an expiry takes down service-to-service traffic.
- One shared key across all clients or environments, making revocation and attribution impossible.
- Authenticating the service but never authorising its actions, so any compromised workload calls anything.

## Interview follow-ups

**Q1. Key, signing, or mTLS for partner APIs?** Keys for identification/quotas plus signing for integrity and replay resistance; mTLS when partners can manage certificates.

**Q2. What does signing add over a key over TLS?** Request binding and replay protection that survive proxies and log leaks; the secret itself never travels.

**Q3. Why does mTLS need automation?** Short-lived certificates are the security benefit; manual issuance/rotation at scale guarantees expiry outages.

**Q4. Authentication done — what remains?** Authorisation by service identity and scope, network policy, rate limits, and anomaly detection on credential use.

## Deep dive — derivations, edge cases and decision rules

**What a stolen artefact buys.** Compare mechanisms by replay economics. A bearer API key of $k$ random bits cannot be guessed — $2^{128}$ for a typical key — but theft is total: one copy authenticates forever until revocation. HMAC signing converts theft of a *message* into near-nothing: the signature covers method, path, timestamp, and body hash, so a captured request is replayable only inside the skew window $w$ and only byte-identically. If the server also caches seen nonces for $w$ seconds, replay success drops to zero even inside the window, at a storage cost of $\lambda w$ nonces; at $\lambda = 5{,}000$ requests/second and $w = 300$ s that is 1.5 million short entries, a few tens of megabytes:

$$\text{nonce cache} = \lambda \cdot w = 5{,}000 \times 300 = 1.5 \times 10^6 \text{ entries}$$

mTLS changes the theft model again: the private key never traverses the network, so passive capture yields nothing, and short certificate lifetimes (hours in mesh systems) bound even key-extraction damage. Verification cost differs by orders of magnitude but rarely binds: HMAC-SHA256 over a small canonical string is sub-microsecond to a few microseconds, a TLS handshake with client-certificate verification is milliseconds but amortised over a pooled connection, so per-request cost tends to zero with keep-alive. The operational cost curve is the real differentiator — keys need inventory and rotation discipline, signing needs canonicalisation test vectors shared with every partner, mTLS needs automated PKI — and each cost is paid whether or not an attack ever comes.

**Second example (hypothetical).** A hypothetical logistics platform has 800 warehouse partners sending 1.2 million shipment updates daily, about 14 requests/second average, 90/second at peak. API keys alone would suffice for identification, but updates trigger billing, so partners also HMAC-sign with a 5-minute window and nonce caching: peak nonce storage is $90 \times 300 = 27{,}000$ entries, negligible. Internally, 40 microservices use mesh mTLS with 24-hour certificates, i.e. 40 rotations daily, fully automated. Sensitivity check: doubling partner count to 1,600 doubles key-inventory and support burden but leaves signing cost unchanged; halving the skew window to 150 seconds halves nonce storage yet risks rejecting partners whose clocks drift, turning a security parameter into an availability incident. Doubling certificate lifetime to 48 hours halves rotation operations but doubles the window in which an extracted key remains useful — acceptable internally, where extraction implies host compromise anyway.

**Edge cases beyond the usual list.** Canonicalisation mismatches — Unicode normalisation, query-parameter ordering, trailing slashes, duplicate headers — cause valid signatures to fail, and partners then pressure you to widen acceptance until verification is decorative; publish test vectors and a reference signer. Large or streaming bodies cannot always be hashed before sending, forcing chunked-signing schemes or signed headers only, which reopens body-substitution. Keys embedded in mobile or desktop apps are extractable by definition and identify the app build at best, never the user. Certificate identity must be read from SAN/SPIFFE fields, not a free-text CN an attacker-controlled CA process might mint. A TLS-terminating load balancer silently strips client-certificate identity unless it forwards it in a header that only it can set — and that header must be stripped from external requests.

**Decision rules.** If partners are external and heterogeneous, then use scoped API keys plus HMAC signing, because certificate management across organisations fails operationally before it fails cryptographically. If both ends are your workloads, then use mTLS with automated short-lived certificates, because identity then survives network repositioning. If requests pass through TLS-terminating intermediaries you do not control, then sign requests, because transport identity will not survive the hop. If a credential cannot be rotated with overlap, then treat that as a defect to fix before launch, because the first leak will otherwise force downtime.

### Sources
- [AWS Signature Version 4 signing process](https://docs.aws.amazon.com/IAM/latest/UserGuide/reference_sigv.html)
- [SPIFFE overview: workload identity](https://spiffe.io/docs/latest/spiffe-about/overview/)

## Cheat sheet

- API key = bearer secret: hash at rest, header only, scope, rotate with overlap.
- HMAC signing binds method/path/timestamp/body; 5-min skew window stops replay.
- mTLS + SPIFFE identity: strong workload auth, automated short-lived certs.
- Authenticate the workload, then authorise by identity and scope.
- Layer mechanisms; a stolen artefact should buy as little as possible.
