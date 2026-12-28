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

## Deep dive — derivations, edge cases and decision rules

A second scenario stresses distribution rather than storage: a flash-sale scale-out where $4{,}000$ fresh nodes start within $10$ minutes and each pulls a $1.2$ GB image, of which $900$ MB is a shared base layer and $300$ MB is application-specific. Naive pulling moves $4{,}000\times1.2\text{ GB}=4.8$ TB. Spread over $600$ seconds that requires $8$ GB/s, or $64$ Gbps, of registry egress sustained, before retries. If the registry or its network path delivers $20$ Gbps, image pull alone stretches scale-out to about $32$ minutes, and the sale is over before capacity arrives.

Layer sharing and caching change the numerator:

$$B_{\text{pull}}=N\left[(1-h_{\text{base}})L_{\text{base}}+(1-h_{\text{app}})L_{\text{app}}\right]$$

With a node-local or peer-to-peer cache achieving $h_{\text{base}}=0.95$ and $h_{\text{app}}=0.5$, transferred bytes fall to $4{,}000\times(45+150)\text{ MB}=780$ GB, a $6.2\times$ reduction. Sensitivity to image hygiene is direct: removing $400$ MB of build tools and test data from the application layer cuts uncached pull volume by a third and also shrinks scan time and attack surface. Pre-pulling images to node pools during quiet hours converts the problem into a forecasting exercise; the cost is storing images on nodes that may never run them, plus invalidation discipline when a vulnerable digest must be evicted from every cache, not just the registry.

Scanning has its own queueing behaviour. Suppose $300$ services deploy $40$ times daily and each scan takes $6$ minutes of scanner capacity. Daily scan load is $240$ scanner-minutes, trivial. But a base-image CVE disclosure triggers rescans of $12{,}000$ stored digests; at $6$ minutes each that is $1{,}200$ scanner-hours, so prioritisation by whether a digest is actually running in production is essential. Rescanning everything uniformly delays the answer to the only urgent question, which running workloads are exposed. SBOM indexing answers that from metadata in minutes, reserving deep rescans for affected images.

Admission verification can become an availability dependency. If every pod start checks signature and provenance against a remote service with $99.9\%$ availability, a registry-side outage blocks recovery during an unrelated incident. Caching verification results by digest on nodes, with short TTLs and fail-closed behaviour for new digests but fail-open for already-verified running digests, balances supply-chain integrity against recovery. Break-glass paths must be logged and time-boxed, or they become the permanent bypass.

Rules: if projected pull bandwidth exceeds half the registry egress capacity, then deploy peer caching, pre-pull, or regional replicas before the event. If application layers exceed $500$ MB, then audit image contents before buying bandwidth. If a CVE affects a base layer, then query SBOMs for running digests first and rescan in exposure order. If admission verification is on the pod-start path, then cache by digest and define outage behaviour explicitly. If caches hold revoked digests, then eviction must propagate as fast as deployment itself.

Registry cost itself is rarely the issue; failed deploys are. If $40$ deploys/day each roll to $200$ nodes and image pull failure rate is $0.5\%$ per node, expect about $40$ failed pulls daily, each adding retry delay and occasionally wedging a rollout. Digest-pinned references plus pre-pull verification in staging catch corrupt or missing layers before production. Garbage collection needs the same care: deleting untagged layers that a rollback digest still references converts a routine rollback into an outage. Retention should be computed from deployment records and rollback windows, then audited, rather than from tag age alone.

Signing key and identity design deserve the same rigour as scanning. Keyless signing binds signatures to the CI workflow identity, so policy should pin the repository, workflow path and branch or environment that may sign production images. A signature from a developer's laptop workflow, however valid cryptographically, must not satisfy admission. Rotate and revoke by identity rather than by key where possible, and log every admission rejection; a sudden rise in rejections often signals pipeline misconfiguration before it signals attack, and either way it needs an owner.

### Sources
- [What is Amazon ECR](https://docs.aws.amazon.com/AmazonECR/latest/userguide/what-is-ecr.html)
- [Artifact Registry overview](https://cloud.google.com/artifact-registry/docs/overview)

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
