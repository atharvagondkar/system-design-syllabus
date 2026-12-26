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

## Cheat sheet

- TLS 1.3: 1 RTT, ECDHE forward secrecy, resumption PSK, 0-RTT with replay caveat.
- Chain of trust: leaf → intermediate → root; verify hostname, expiry, revocation (OCSP staple).
- Termination point trades latency vs plaintext exposure vs ops.
- Automate certificates (ACME, short lifetimes); expiry outages are self-inflicted.
- mTLS gives workload identity for service-to-service authorisation.
