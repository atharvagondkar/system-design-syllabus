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

## Cheat sheet

- API key = bearer secret: hash at rest, header only, scope, rotate with overlap.
- HMAC signing binds method/path/timestamp/body; 5-min skew window stops replay.
- mTLS + SPIFFE identity: strong workload auth, automated short-lived certs.
- Authenticate the workload, then authorise by identity and scope.
- Layer mechanisms; a stolen artefact should buy as little as possible.
