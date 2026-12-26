---
title: Encryption in transit and at rest; key management (KMS)
group: 11 · Security & privacy
order: 224
---
# Encryption in transit and at rest; key management (KMS)

## Definition

Encryption in transit protects data moving over networks, principally TLS 1.2+ with strong cipher suites and certificate validation; encryption at rest protects stored data on disks, databases, and object storage, typically AES-256 with keys managed by a KMS (key management service). Envelope encryption ties them together: data keys encrypt the data, a key-encryption key in the KMS encrypts the data keys, and the KMS enforces access policy, auditing, and rotation. The cryptography is rarely the weak point — key management, certificate lifecycle, and plaintext copies in logs and backups are.

## Intuition

Encryption answers 'what if someone obtains the bytes?' — a tapped network, a stolen disk, a leaked snapshot. It does not answer 'what if someone obtains valid credentials?', which is why encryption complements access control rather than replacing it. The operational heart is keys: whoever controls the keys controls the data, so keys live in dedicated hardware-backed services with strict policy, while data keys rotate routinely and plaintext keys exist only in memory, briefly.

## Diagram

```
[Client] ==TLS==> [Service] ==TLS==> [DB / storage]
[Data at rest] --envelope encryption--> [DEK] --wrapped by--> [KMS key]
```

## How it works / Formal theory

TLS terminates at load balancers or services with certificates from automated issuance (ACME/Let's Encrypt externally, internal PKI for service-to-service, mTLS where workload identity matters). TLS 1.3 removes obsolete ciphers and shortens handshakes; HSTS prevents downgrade; certificate expiry monitoring prevents the classic self-inflicted outage. End-to-end questions matter: TLS to the load balancer with plaintext behind it is a trust decision about the internal network, increasingly rejected in favour of re-encryption or mTLS throughout.

At rest, storage-level encryption (cloud volumes, object storage SSE) is table stakes and protects against media theft, not application compromise. Envelope encryption per tenant or per dataset enables crypto-shredding — deleting a tenant's key renders their data unrecoverable, satisfying erasure duties — and limits blast radius of a single key compromise.

```
envelope: KEK (in KMS/HSM) encrypts DEK; DEK encrypts data; store wrapped DEK with data
rotation: new DEKs for new data; re-wrap or re-encrypt on schedule/compromise
access: KMS policy + audit log every decrypt; separate duties for key admins
```

Field-level or client-side encryption protects the most sensitive attributes (payment tokens, health data) even from database administrators and application-tier compromise, at the cost of searchability and key-distribution complexity. Backups, replicas, search indexes, caches, and logs must inherit the same protection, or encryption is theatre with plaintext copies beside it. Algorithm agility — versioned ciphertext formats — allows migration when standards evolve, as post-quantum transition planning now requires.

## Worked example

Hypothetical: a SaaS platform encrypts each tenant's database with a per-tenant data key wrapped by a KMS master key. When a tenant churns and requests erasure, deleting their wrapped key crypto-shreds all copies including backups within minutes, instead of hunting rows across snapshots. When an engineer needs production data access for debugging, KMS policy denies decrypt permission to human roles entirely — applications decrypt, people do not — and every decrypt call is audit-logged. A leaked database snapshot, meanwhile, is ciphertext without KMS access. The architecture's value came from key policy and granularity, not from AES itself, which everyone has.

Key hierarchy design should separate duties: security teams own KMS policy, application teams own data keys through automation, and neither can unilaterally decrypt production data alone. Decrypt-call patterns are a detection signal — volume anomalies or unusual principals requesting decryption often precede or accompany data theft, and alerting on them turns the KMS into a sensor. Cryptographic inventory — where algorithms, key lengths, and certificate types are used — is becoming mandatory preparation for post-quantum migration, which will be a multi-year programme for large estates.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| TLS everywhere + mTLS internal | Protects data in motion; workload identity bonus | Certificate lifecycle automation mandatory; termination points are trust decisions |
| Storage-level at-rest encryption | Transparent, cheap, compliance baseline | Does not stop credential/application compromise; shared keys, coarse granularity |
| Envelope encryption per tenant | Crypto-shredding, blast-radius limits, KMS-audited access | Key management complexity; decrypt latency and KMS availability coupling |
| Field/client-side encryption | Protects sensitive fields even from DB/app compromise | Search/sort limitations; key distribution and recovery complexity |

## Failure modes & traps

- Plaintext copies in logs, backups, search indexes, or analytics exports beside encrypted primaries.
- Keys stored with the data they protect — in the same database, repo, or config — negating encryption entirely.
- Certificate expiry unmonitored, causing an avoidable outage that pressures teams into disabling validation.
- TLS terminated at the edge with plaintext internally across a network assumed friendly without justification.
- KMS permissions granted broadly to human roles, making key policy decorative.
- Ciphertext formats without versioning, blocking algorithm migration and key rotation.

## Interview follow-ups

**Q1. What does at-rest encryption actually protect against?** Media/snapshot theft and unauthorised storage access — not application or credential compromise, which needs access control and field-level protection.

**Q2. Why envelope encryption?** Data keys encrypt data, KMS-held keys wrap data keys: scalable rotation, per-tenant granularity, crypto-shredding, and audited decrypt access.

**Q3. Where should TLS terminate?** As close to the workload as feasible; edge termination with plaintext behind it is an explicit trust decision, increasingly replaced by mTLS throughout.

**Q4. How does crypto-shredding help erasure?** Deleting a tenant's key renders all their ciphertext, including backups, unrecoverable without hunting every copy.

## Cheat sheet

- TLS 1.2+/1.3 in transit, HSTS, automated certs, expiry monitoring.
- AES-256 at rest via envelope encryption: KEK in KMS wraps per-dataset DEKs.
- KMS policy + audit on every decrypt; humans do not hold decrypt rights.
- Per-tenant keys enable crypto-shredding for erasure.
- Encrypt backups, indexes, logs too — plaintext copies void the design.
