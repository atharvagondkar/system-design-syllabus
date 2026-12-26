---
title: Container registries, image supply chain and signing per cloud
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 429
---
# Container registries, image supply chain and signing per cloud

> 18.1 Service mapping & compute across clouds · Priority P1

## Definition

Container registries — Amazon ECR, Google Artifact Registry, Azure Container Registry (ACR) — store, scan, sign and distribute container images (and increasingly Helm charts, language packages, ML models as OCI artifacts). The supply-chain layer around them proves an image was built by your pipeline from known source and is safe to run.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   Container registries, image supply   |
           |      chain and signing per cloud       |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

The registry is the border crossing between build and run. Everything deployed should pass through it with identity papers: a digest (immutable content hash), a signature, an SBOM and a vulnerability scan. Tags are nicknames; digests are identities.

## How it works

Core mechanics: images are content-addressed layers referenced by manifest digest (`sha256:...`). Promotion moves the same digest between repositories/environments — never rebuild per environment. Replication (ECR cross-region, Artifact Registry multi-region, ACR geo-replication) keeps pulls local and survives regional loss; pull-through caches mirror public registries to avoid Docker Hub rate limits and to pin upstream content.

Supply-chain controls, in pipeline order:
1. **Build** in an isolated builder with pinned base images by digest; generate an SBOM (SPDX/CycloneDX) listing packages.
2. **Scan** for CVEs and secrets (ECR Inspector scanning, Artifact Registry vulnerability scanning, Defender for Containers on ACR) with policy gates: no critical fixable CVEs, or an expiring exception.
3. **Sign** the image digest and attest provenance (Sigstore/cosign keyless signing with OIDC identity from CI; SLSA provenance attestations stating builder, source commit, materials).
4. **Verify at admission**: Kubernetes admission controllers (Kyverno, Sigstore policy-controller, Azure Policy) or ECS/Cloud Run deployment policies reject unsigned or unscanned digests.
5. **Lifecycle**: expire untagged and stale images, retain digests referenced by production and rollback windows; immutable tags (ECR tag immutability, ACR lock) prevent silent overwrite.

Registry-specific notes: ECR integrates IAM resource policies and pull-through cache rules; Artifact Registry unifies Docker, Maven, npm, Python in one IAM-governed store with cleanup policies; ACR tiers gate geo-replication and private endpoints (Premium), and Tasks can build/patch images server-side.

```
deploy_reference = registry/repo@sha256:<digest>   # never :latest in production
gate = signature_valid AND provenance_matches_repo AND scan_age < 24h AND no_unwaived_criticals
```

Runtime policy completes the chain: registries should also enforce pull policies — only production identities pull production repositories, break-glass access is logged, and anonymous/public pulls are disabled unless the image is genuinely public. Image freshness policies in admission (deny images older than N days or built from bases with known criticals) force rebuild cadence instead of letting forgotten services run year-old layers. For air-gapped or regulated estates, the same flow runs against a private registry with mirrored, scanned upstream content; the controls do not change, only the network path does. Treat registry availability as tier-1: if nodes cannot pull, autoscaling and recovery stop.

## Worked example

Hypothetical: 300 services, 40 deploys/day, average image 600 MB with shared base layers. Storage is dominated by unique layers; lifecycle rules keeping last 20 digests per service plus anything deployed in 90 days bounds the registry to a few TB. A base-image CVE (e.g. OpenSSL) triggers: rebuild base, rebuild children via dependency graph from SBOMs, scan, sign, promote — the SBOM inventory answers "which running images contain package X?" in minutes instead of a fleet-wide grep. Admission verification means even a compromised developer credential cannot deploy an unsigned image to production.

## Comparisons & trade-offs

| Dimension | ECR | Artifact Registry | ACR |
|---|---|---|---|
| Artifact types | OCI images/charts | OCI + language packages | OCI images/charts |
| Scanning | Inspector (enhanced) | Built-in vuln scanning | Defender for Containers |
| Replication | Cross-region/account | Multi-region repos | Geo-replication (Premium) |
| Signing path | cosign / Notation + IAM | cosign / Binary Authorization | cosign / Notation, content trust legacy |
| Admission pairing | Kyverno/policy-controller | Binary Authorization (GKE/Cloud Run) | Azure Policy for AKS |

## Failure modes & traps

Deploying mutable tags (`:latest`, `:prod`) so rollback and audit are fiction; scanning only at build time while new CVEs publish daily — rescan stored images continuously; signing in the same job that can be modified by the code being signed; base images pulled from public registries at deploy time; lifecycle policies deleting the digest production still runs; exceptions without expiry becoming permanent holes.

## Interview follow-ups

**Q: Tag vs digest in manifests?** A: Digest always for production; tags for human navigation in lower environments, resolved to digests at promotion.

**Q: How do you respond to a critical CVE in production images?** A: Query SBOM inventory, rebuild affected, expedite promotion, verify admission blocks old digest after cutover, report exposure window.

**Q: Keyless signing — why trust it?** A: Short-lived certificates bound to CI OIDC identity, transparency log (Rekor) records signatures; policy checks identity claims, not long-lived keys.

**Q: Registry region outage?** A: Geo-replication plus node image caches; deploys pause, running workloads unaffected; multi-region pull endpoints in manifests.

**Q: SLSA levels in practice?** A: Aim for provenance generated by the build platform (L2/L3-style) with verified source and isolated builders; the attestation is only useful if admission checks it.

## Cheat sheet

- Digests are identity; tags are labels. Promote digests, never rebuild per environment.
- Pipeline: pin bases → SBOM → scan → sign + provenance → admission verification.
- Rescan stored images; CVEs arrive after build.
- Pull-through cache for public images; lifecycle rules with production-digest retention.
- ECR / Artifact Registry / ACR; cosign + SLSA provenance as the portable layer.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- AWS Documentation, Create an Amazon EKS Auto Mode cluster: https://docs.aws.amazon.com/eks/latest/userguide/create-cluster-auto.html
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
