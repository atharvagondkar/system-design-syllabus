---
title: TLS handshake, certificates and termination
group: 2 · Fundamentals
order: 23
---
# TLS handshake, certificates and termination

> 2.1 Networking & protocols · Priority P1

## Definition

TLS (Transport Layer Security) encrypts and authenticates a connection: the server presents a certificate chain binding its public key to a domain, signed by a certificate authority the client trusts; both sides derive session keys via (EC)DHE key exchange, giving confidentiality, integrity and forward secrecy. **Termination** is where TLS is decrypted — edge/CDN, load balancer, or the service itself — deciding where plaintext exists and who manages certificates.

## Intuition

TLS placement is simultaneously a latency decision (handshake RTTs, session resumption), a security decision (where plaintext and private keys live), and an operational decision (certificate issuance/rotation across fleets). Interviewers probe it because "HTTPS everywhere" is easy to say and the details — mTLS between services, termination at the edge vs end-to-end — reveal production maturity.

## Diagram

```text
Client --ClientHello (SNI, key share)--> Server
Client <--ServerHello + cert + Finished-- Server   (1 RTT, TLS 1.3)
Client --Finished + HTTP request--------> Server
Termination: at edge/LB (inspect, route) vs passthrough to backend
             (end-to-end, backend sees client cert)
```

## How it works / Formal theory

TLS 1.3 handshake (1 RTT):

```text
ClientHello: supported versions/ciphers, key share (ECDHE), SNI (hostname)
ServerHello: chosen cipher, key share; then encrypted:
             certificate chain, CertificateVerify (signature), Finished
Client: verifies chain to trusted root, hostname match, expiry;
        Finished -> application data flows
Session resumption: pre-shared key tickets -> 1 RTT, or 0-RTT early data
                    (replay risk: idempotent requests only)
```

TLS 1.2 needed 2 RTT and allowed non-forward-secret RSA key transport; 1.3 mandates ephemeral key exchange (forward secrecy: compromising the server key later does not decrypt recorded traffic) and encrypts most of the handshake.

Certificate operations: automated issuance (ACME/Let's Encrypt style), short lifetimes (weeks) with automated rotation, OCSP stapling for revocation status without client latency/privacy leaks, CAA DNS records restricting which CAs may issue. SNI lets one IP serve many certificates; encrypted ClientHello (ECH) hides SNI for privacy.

Termination options:

```text
Edge/CDN termination   lowest client latency, cacheable; plaintext inside
                       provider network; re-encrypt to origin
LB termination         central cert management; plaintext LB->service
                       (often re-encrypted in zero-trust setups)
Service termination    end-to-end encryption; cert on every instance,
                       automation mandatory; LB becomes L4 passthrough
mTLS service-to-service both sides present certs; identity for authz,
                       SPIFFE-style workload identity, short-lived certs
```

CPU cost: handshake is asymmetric-crypto heavy (ECDHE + signing); session resumption and connection reuse amortise it. At high connection rates, TLS termination capacity sizes edge fleets.

## Worked example (hypothetical)

Hypothetical global API, mobile clients, RTT to nearest edge 30 ms, to origin region 120 ms. Terminating TLS at the edge: handshake 1 RTT × 30 ms instead of 120 ms, saving ~90 ms per cold connection; resumption tickets shared across edge fleet enable 0/1-RTT reconnects. Edge re-encrypts to origin over persistent, pooled connections (handshake cost amortised to near zero). Internal services use mTLS with 24-hour certificates issued by an internal CA, identity-based authorisation per service. Trade-off stated: plaintext exists at the edge provider — acceptable for public API traffic, not for regulated payloads, which would terminate at origin and pay the latency.

```text
client --TLS(1 RTT, edge)--> CDN edge --TLS pooled--> origin LB
origin: gateway --mTLS--> services (workload identity certs)
cert automation: ACME at edge; internal CA + auto-rotation inside
```

## Comparisons & trade-offs

| Termination point | Latency | Plaintext exposure | Ops burden |
|---|---|---|---|
| CDN edge | Lowest | Provider network | Provider-managed certs |
| Load balancer | Low | Internal network | Centralised certs |
| Service (end-to-end) | Higher (origin RTT) | Minimal | Cert automation everywhere |
| mTLS internal | Handshake per conn (pooled) | Minimal | Internal PKI to run |

## Failure modes & traps

- **Expired certificate outage**: the classic; automate issuance/rotation and alert on expiry horizon.
- **0-RTT replay**: early data replayable; restrict to idempotent requests.
- **TLS interception breaking pinning**: certificate pinning in mobile apps vs rotation — pin backup keys or avoid pinning.
- **Handshake CPU saturation**: connection floods exhaust asymmetric crypto; resumption, rate limits, hardware acceleration.
- **Clock skew**: certificate validity checks fail on badly skewed client/server clocks.

## Interview follow-ups

**Q: Why forward secrecy?**
A: Ephemeral session keys mean later key compromise cannot decrypt recorded traffic.

**Q: Terminate at LB or pass through?**
A: Terminate for L7 routing/inspection and central certs; passthrough when end-to-end encryption is a compliance requirement.

**Q: How do services authenticate each other?**
A: mTLS with short-lived workload certificates; authorisation policy on identity, not IP.

**Q: Certificate rotation without downtime?**
A: Overlap validity, deploy new cert before old expires, automate; monitor expiry as an SLO.

**Q: TLS 1.3 vs 1.2 latency?**
A: 1 RTT vs 2 RTT handshake; 1.3 also encrypts handshake and mandates forward secrecy.

## Deeper mechanics

Certificate transparency and revocation complete the trust picture. Public certificates are logged in append-only transparency logs, letting domain owners detect mis-issuance; monitoring those logs for your domains is cheap insurance. Revocation remains the weak joint: CRLs are bulky and OCSP queries leak browsing behaviour and add latency, so stapling plus short certificate lifetimes are the practical mitigation — a compromised short-lived certificate expires before revocation would propagate. Internally, the same automation principle applies with a private CA: workload certificates lasting hours, issued after attestation of identity, rotated without human involvement. Key management deserves one sentence in any design: private keys live in HSMs or cloud KMS where feasible, never in source control or plain environment variables, with access audited. Interviewers rarely demand PKI depth, but a candidate who mentions expiry alerting, automated rotation and stapling unprompted signals they have operated TLS rather than merely enabled it.

## Deep dive — derivations, edge cases and decision rules

### What the handshake actually computes

TLS 1.3's one-round-trip handshake rests on ephemeral Diffie-Hellman. Client and server each generate a private scalar ($a$ and $b$) and exchange public shares $g^a$ and $g^b$ in the ClientHello and ServerHello key-share extensions; both compute the shared secret $g^{ab}$ without transmitting it. That secret feeds a key schedule built from HKDF, deriving separate handshake and application traffic keys, so compromise of the server's long-term signing key later does not expose recorded sessions — forward secrecy follows from the ephemerality of $a$ and $b$, which are discarded after use. Authentication is separate from key agreement: the server signs the handshake transcript (CertificateVerify) with the private key matching its certificate, and the client verifies the chain leaf to intermediate to trusted root, the hostname against the certificate's subject alternative names, and the validity window against its clock. Each check is a distinct failure surface, which is why "TLS error" is not a diagnosis.

Latency and CPU both derive from where the handshake terminates. A cold connection costs one round trip for TLS 1.3 (two for TLS 1.2) plus asymmetric operations: typically one ECDHE computation and one signature on the server. If a terminator handles $c$ new connections per second and each handshake costs $t$ CPU-seconds of asymmetric work, cores required just for handshakes are approximately

$$
\text{cores} \approx c \times t
$$

before any symmetric record encryption, which is comparatively cheap and often hardware-accelerated. Session resumption with pre-shared-key tickets replaces the asymmetric work with symmetric operations and can enable 0-RTT early data, at the price of replay exposure for that early data.

### Second worked example (hypothetical): termination placement sensitivity

Hypothetical: a global API sees 40,000 new TLS connections per second at peak across its edge fleet, and a full handshake costs a hypothetical 0.4 ms of CPU. Handshake load is $40{,}000 \times 0.0004 = 16$ cores fleet-wide — trivial. Now suppose a reconnect storm after a mobile network outage multiplies new connections tenfold for two minutes: 160 cores of pure handshake work, concentrated wherever clients land, while resumption tickets cut per-connection cost by roughly an order of magnitude if clients present them. Placement sensitivity is sharper for latency: terminating at an edge 25 ms away versus an origin 140 ms away saves about 115 ms on every cold connection, but if 95% of requests reuse pooled connections, the average saving per request falls to about 6 ms. The decision therefore hinges on connection churn, not request rate: high-churn mobile traffic justifies edge termination, while pooled server-to-server traffic gains almost nothing and may prefer end-to-end encryption with mTLS identity.

### Edge cases and failure analysis

Certificate expiry remains the most common self-inflicted TLS outage, and its blast radius is total for the affected name; the mitigations are automated issuance (ACME), short lifetimes, overlapping rotation, and alerting on days-to-expiry rather than on failure. Clock skew breaks validity checks in both directions, so time synchronisation is part of the TLS system whether planned or not. Revocation is structurally weak: CRLs are large, OCSP lookups leak privacy and add latency, so stapling plus short-lived certificates is the practical combination. SNI exposes the hostname in cleartext in the ClientHello unless encrypted ClientHello is deployed, which matters for privacy analysis but also for routing: SNI-based routing at a load balancer is exactly what passthrough designs rely on, and ECH removes that signal. Middlebox interception with enterprise roots breaks certificate pinning and any design that assumes end-to-end authentication. Finally, ticket keys for resumption, if shared across a fleet and rotated rarely, quietly weaken forward secrecy for resumed sessions; rotate them frequently and scope them.

### Decision rules

- Terminate at the edge when connection churn is high and round trips are long; terminate at the service when plaintext exposure or compliance forbids intermediaries, and state which constraint decided.
- Automate issuance and rotation with lifetimes of weeks (public) or hours (internal workload certificates); alert at a fixed expiry horizon, never rely on memory.
- Enable session resumption everywhere, but restrict 0-RTT early data to idempotent requests and rotate ticket keys on a short cycle.
- Use mTLS with short-lived workload identity for service-to-service calls; authorise on identity, not source IP.
- Staple OCSP responses, publish CAA records restricting issuers, and monitor certificate-transparency logs for your names.
- Size terminators by new-connections-per-second times handshake CPU, with headroom for reconnect storms, not by request rate.

### Sources

- [RFC 8446: The Transport Layer Security (TLS) Protocol Version 1.3](https://www.rfc-editor.org/rfc/rfc8446)
- [RFC 8555: Automatic Certificate Management Environment (ACME)](https://www.rfc-editor.org/rfc/rfc8555)

## Cheat sheet

- TLS 1.3: 1 RTT, ECDHE forward secrecy, resumption PSK, 0-RTT with replay caveat.
- Chain of trust: leaf → intermediate → root; verify hostname, expiry, revocation (OCSP staple).
- Termination point trades latency vs plaintext exposure vs ops.
- Automate certificates (ACME, short lifetimes); expiry outages are self-inflicted.
- mTLS gives workload identity for service-to-service authorisation.
