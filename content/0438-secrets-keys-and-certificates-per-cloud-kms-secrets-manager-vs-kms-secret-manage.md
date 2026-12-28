---
title: Secrets, keys and certificates per cloud: KMS/Secrets Manager vs KMS/Secret Manager vs Key Vault
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 438
---
# Secrets, keys and certificates per cloud: KMS/Secrets Manager vs KMS/Secret Manager vs Key Vault

> 18.2 Landing zones, identity & networking · Priority P1

## Definition

Secrets, key and certificate management covers three related services per cloud: a secrets store (AWS Secrets Manager / SSM Parameter Store, GCP Secret Manager, Azure Key Vault secrets), a KMS for encryption keys (AWS KMS, Cloud KMS, Key Vault keys / Managed HSM), and certificate issuance (ACM, Certificate Manager, Key Vault certificates). Together they ensure credentials are short-lived, rotated, access-logged and never baked into code or images.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   KMS/Secrets Manager vs KMS/Secret    |
           |          Manager vs Key Vault          |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

The goal is to make stolen credentials boring: scoped to one service, expired in minutes or hours, useless from another network, and alarmed on use. Managed identity removes most secrets entirely; what remains (third-party API keys, database passwords) belongs in a vault with rotation, not environment variables.

## How it works

- **Secrets stores**: versioned secrets with IAM/RBAC access, audit logging, automatic rotation (Secrets Manager Lambda rotation for RDS/Redshift/document DBs; Secret Manager rotation notifications to Pub/Sub for custom rotators; Key Vault rotation policies and Event Grid notifications). Workloads fetch at startup or via sidecar/agent (External Secrets Operator syncing into Kubernetes, CSI drivers mounting as files) with caching and refresh.
- **KMS**: envelope encryption — data keys encrypt data, KMS keys (in HSMs, FIPS 140-2/3 validated) encrypt data keys. Key policies/ IAM decide who can decrypt; every decrypt is an auditable API call, which is both a security feature and a scaling/cost consideration (cache data keys, use KMS grants and caching SDKs). Customer-managed keys (CMK) give revocation control; bring-your-own-key and external key stores (AWS XKS, GCP EKM, Azure Managed HSM) serve sovereignty requirements at latency/availability cost.
- **Certificates**: ACM issues and auto-renews public/private certs for AWS services (private CA via ACM PCA); GCP Certificate Manager with managed certs for load balancers and Certificate Authority Service for private PKI; Azure Key Vault integrates public CAs and auto-renewal for App Gateway/Front Door/App Service. SPIFFE/SPIRE or cert-manager issue short-lived workload certificates inside Kubernetes.

Rotation design: dual-credential windows (old and new valid during rollout), rotation frequency by risk (DB passwords 30–90 days, API keys on personnel change, certificates automated well before expiry), and break-glass procedures tested — a vault outage must not become a fleet outage, so clients cache with TTL and fail static.

```
envelope: ciphertext = AES-GCM(data_key, plaintext); stored_key = KMS_Encrypt(data_key)
blast_radius(stolen_secret) ∝ scope × lifetime × network_reachability   (minimise all three)
```

Access policy: per-service identity can read only its secrets (resource policies, IAM conditions, Key Vault RBAC per object), network restrictions via private endpoints, and alerting on unusual read volume or dormant-secret access — a secret nobody has read in 90 days being read at 3 a.m. is a signal.

## Worked example

Hypothetical: 120 microservices, each with DB credentials and 2 third-party keys. Before: secrets in CI variables and Kubernetes Secrets (base64, etcd-encrypted but broadly readable). After: workload identity for cloud APIs (no stored cloud keys), External Secrets Operator syncing from the vault with per-service IAM scoping, RDS passwords rotated every 30 days by Secrets Manager with dual-user rotation so connections never break, third-party keys rotated quarterly with overlap. Audit: every secret read logged to the security account; a quarterly report lists secrets with no reads (delete), no rotation (fix), or readers outside their service (investigate). Incident drill: revoke one service's vault access and confirm only that service degrades.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Secrets | Secrets Manager, Parameter Store | Secret Manager | Key Vault (secrets) |
| Keys | KMS, CloudHSM, XKS | Cloud KMS, EKM | Key Vault keys, Managed HSM |
| Certificates | ACM, ACM PCA | Certificate Manager, CA Service | Key Vault certs |
| Rotation | Built-in for AWS DBs | Notifications + custom rotators | Rotation policies, Event Grid |
| K8s integration | External Secrets, CSI | External Secrets, CSI | CSI provider, External Secrets |

## Failure modes & traps

Secrets in git history (rotation, not deletion, is the fix); one shared vault identity for all services; rotation that breaks consumers lacking dual-credential support; KMS key deletion scheduling destroying data after the waiting period; certificate expiry from manual processes; vault access logs nobody monitors; encryption with CMK but key policy granting decrypt to the whole account, negating the point.

## Interview follow-ups

**Q: Envelope encryption why?** A: KMS never sees bulk data; data keys are local and fast, KMS controls and audits the wrapping keys, revocation disables data access centrally.

**Q: Secret zero problem — how does a workload authenticate to the vault?** A: Platform identity (instance/task/pod identity, managed identity) — no bootstrap secret; attestation where available.

**Q: Multi-region secrets?** A: Replicate secrets/keys per region (multi-region KMS keys, vault replication), consumers read locally, rotation coordinated to avoid split-brain credentials.

**Q: Developer access to production secrets?** A: Deny by default; just-in-time, approved, logged access for incidents; masked values in tooling.

**Q: Prove rotation works?** A: Rotation success metrics and alarms, game-day revocation, consumers tested against dual-credential windows in staging.

## Deep dive — derivations, edge cases and decision rules

### Why data-key caching decides KMS throughput

Envelope encryption moves the bottleneck from cryptography to API call rate. If every record decryption calls KMS (AWS KMS, Cloud KMS, Key Vault), then decrypt throughput equals your KMS request quota, and latency includes a network round trip. Caching the unwrapped data key locally for TTL $\tau$ changes the call rate to

$$R_{KMS} \approx \frac{N_{keys}}{\tau} + R_{miss}, \qquad E[\text{records per data key}] = \frac{\lambda \tau}{N_{keys}}$$

where $\lambda$ is record throughput. The security trade is explicit: a longer $\tau$ means a compromised host exposes plaintext data keys for longer, and revoking the KMS key does not recall data keys already cached. Encryption-context binding (AWS KMS) or additional authenticated data ties a data key to a tenant or purpose, so a key unwrapped for one context cannot be replayed for another; omitting context turns any decrypt permission into a skeleton key for every ciphertext under that KMS key. Per-tenant KMS keys invert the problem: isolation improves, but key count, policy size, and per-key quota fragmentation grow linearly with tenants.

### Second example: payment-token vault

Imagine a hypothetical tokenisation service storing $90$ million card tokens, detokenising $12{,}000$ times per second at peak across $60$ hosts, with one data key per $10{,}000$-token shard, giving $9{,}000$ data keys. Without caching, KMS sees $12{,}000$ decrypt calls per second, beyond typical per-key quotas and adding several milliseconds each. With a $300$-second cache TTL and uniform shard access, steady-state KMS load falls to about $9{,}000/300 = 30$ calls per second per full cache population, and each cached key serves roughly $12{,}000 \times 300 / 9{,}000 = 400$ detokenisations. Sensitivity: cutting TTL to $30$ seconds for faster revocation raises KMS load tenfold to about $300$ calls per second — still feasible — while cutting shard size to $1{,}000$ tokens multiplies distinct keys to $90{,}000$ and pushes the $30$-second-TTL design to $3{,}000$ calls per second, where quota and cost bite. The design lever is therefore shard granularity first, TTL second.

### Edge cases that page people

Key rotation re-wraps data keys only when they are next used or explicitly re-encrypted; dormant ciphertexts may sit under an old key version for years, so disabling that version breaks archives nobody tested. Scheduled key deletion with a waiting period is irreversible once the window closes, and cross-account grants can leave the data owner unable to decrypt after a grant is revoked. Certificate automation fails quietly when DNS validation records are cleaned up by an unrelated IaC change, surfacing only at renewal, weeks later. Secret rotation with a single credential slot forces a window where some consumers hold the old value and others the new, so any consumer caching beyond the overlap fails authentication in a pattern that looks like an outage.

### Decision rules

- If decrypt rate exceeds $10\%$ of KMS quota, then cache data keys with a TTL you can defend in a threat model, not one chosen for convenience.
- If tenant isolation is a regulatory requirement, then use per-tenant keys or encryption context per tenant, and budget quota per tenant accordingly.
- If a secret's consumers cannot tolerate dual credentials, then fix the consumers before shortening rotation intervals below $30$ days.
- If certificate renewal depends on DNS or HTTP validation, then alarm on validation-record drift, not only on days-to-expiry.

Certificate lifetimes are converging on the same logic as secret lifetimes: shorter is safer only when automation is proven. A $90$-day certificate renewed automatically at day $60$ with alerting on failed validation is operationally safer than a one-year certificate renewed by calendar reminder, because the renewal path is exercised four times as often. Private PKI for workload identity pushes this further, with certificates measured in hours issued by SPIFFE/SPIRE or cloud certificate authorities, so revocation becomes mostly unnecessary — expiry does the work, provided clock skew across the fleet is monitored.

### Sources

- [AWS KMS concepts and envelope encryption](https://docs.aws.amazon.com/kms/latest/developerguide/concepts.html)
- [Google Cloud Secret Manager overview](https://cloud.google.com/secret-manager/docs/overview)

## Cheat sheet

- Managed identity first; vault what remains; rotate with overlap.
- Envelope encryption: data keys local, KMS keys audited and revocable.
- ACM / Certificate Manager / Key Vault certs — automate renewal, alarm on failure.
- Per-service scoping, private endpoints, read auditing, dormant-secret alerts.
- Cache with TTL so vault outage ≠ fleet outage.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
