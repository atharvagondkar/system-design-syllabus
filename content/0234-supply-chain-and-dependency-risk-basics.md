---
title: Supply-chain and dependency risk basics
group: 11 · Security & privacy
order: 234
---
# Supply-chain and dependency risk basics

## Definition
Software supply-chain risk is the exposure created by everything you did not write but ship or run: open-source libraries and their transitive dependencies, container base images, build tools, CI/CD plugins, package registries, and the people/accounts that can publish them. A compromise anywhere in that chain — a hijacked maintainer account, a typosquatted package, a malicious build step — executes with your application's privileges inside your customers' trust boundary. Basics means knowing what you depend on (inventory/SBOM), pinning and verifying it, minimising privilege in build and runtime, and being able to patch fast when (not if) a component is compromised.

## Intuition
You are not only shipping your code; you are shipping the transitive closure of everyone else's code, plus the factory that assembled it. A modern service may contain 500–2,000 packages, most never consciously chosen. Attackers therefore target the weakest maintainer or the build pipeline rather than your hardened production servers — the SolarWinds and xz Utils incidents are the canonical examples of build-time and maintainer-trust compromise respectively, and Log4Shell showed how one ubiquitous transitive library creates an industry-wide emergency.

## Diagram

```
[Dependencies] --> [Lockfile: pinned hashes] --> [CI: scan + test]
[Build] --> [Signed artifact + SBOM] --> [Deploy]  (patch fast, pin exact)
```

## How it works / Formal theory
**Inventory.** Generate a software bill of materials (SBOM, SPDX or CycloneDX format) from the build, not by hand, covering direct and transitive dependencies with exact versions and hashes. You cannot patch what you cannot find: when a CVE drops, the first question is 'where does this run?' and the answer should be a query, not an archaeology project. Track also base images, GitHub Actions/third-party CI steps, and SaaS with production access.

**Pinning and verification.** Lockfiles with cryptographic hashes (npm package-lock integrity, pip --require-hashes, Go module sums) make builds reproducible and detect registry tampering. Pin CI actions and base images by digest, not mutable tag (`image@sha256:...`, `actions/checkout@<full-sha>`). Verify signatures where available (Sigstore/cosign for images and artefacts, SLSA provenance attestations describing who built what from which source). Prefer private artefact proxies/mirrors so a registry outage or yanked package does not break builds, and so new versions pass through quarantine/scanning before use.

**Dependency hygiene.** Minimise dependency count — each package is attack surface and maintenance debt; prefer standard library for trivial functions (the left-pad lesson). Automate update PRs (Dependabot/Renovate) with CI gates, prioritising security patches within days, not quarters; stale dependencies accumulate known CVEs. Vet new dependencies: maintenance activity, maintainer count, download trends, licence, install scripts (npm postinstall scripts run arbitrary code at install time — disable or allowlist them). Watch for typosquatting and dependency confusion: internal package names must be reserved/scoped in public registries or resolved only from private feeds, since build tools that fall back to public registries can be tricked into fetching an attacker's higher-versioned public package.

**Build and runtime hardening.** CI runners are production-equivalent targets: short-lived OIDC credentials instead of long-lived cloud keys, least-privilege tokens per job, protected branches and required reviews, no secrets available to pull-request builds from forks. Sign release artefacts and verify signatures at deploy time (admission controllers). Runtime: distroless/minimal images, non-root, read-only filesystems, egress restrictions so a compromised library cannot exfiltrate freely, and vulnerability scanning of images continuously (new CVEs appear against old images).

**Response readiness.** Precompute the playbook: query SBOM for affected component, rebuild with patched version, redeploy fleet, rotate secrets the component could have accessed. Mean time to patch is the metric that converts a CVE from breach to non-event.

## Worked example
Hypothetical: a payments service ships a container with 847 packages in its SBOM, including a transitive JSON parser. A critical RCE CVE is published at 09:00. With inventory: one query lists 14 services containing the vulnerable version by 09:10; automated PRs bump the parser (or its parent) by 10:00; CI plus canary deploy completes by 13:00; secrets accessible to those services are rotated the same day. Without inventory, the same exercise historically takes days of grep-and-guess across repositories while scanners and attackers race. Cost side: pinning by digest and a private registry mirror add minor pipeline complexity; dependency-update automation generates perhaps 30 PRs/week across the org, of which security ones are fast-tracked and the rest batched — budget roughly 2–4 engineer-hours/week to keep the queue near zero, far cheaper than one emergency weekend.

## Comparisons & trade-offs
| Control | Prevents / detects | Cost | Gap it leaves |
|---|---|---|---|
| SBOM + asset inventory | Finds exposure fast | Low, automated | Does not prevent compromise |
| Lockfiles + hash pinning | Registry tampering, drift | Low | Pinned version may itself be malicious |
| Signature/provenance (Sigstore, SLSA) | Build tampering, impostor artefacts | Medium | Signing key/pipeline compromise |
| Private registry + quarantine | Typosquat, confusion, yanked packages | Medium | Internal mirror becomes critical infra |
| Automated updates | Known-CVE window | Ongoing review load | Malicious new version auto-adopted without quarantine |
| Minimal images, egress limits | Blast radius at runtime | Medium | Does not stop in-process data access |
| CI OIDC + least privilege | Credential theft from builds | Low–medium | Compromised maintainer still ships code |

## Failure modes & traps
- **Floating versions** (`latest`, `^` ranges without lockfiles, mutable image tags) so builds silently change overnight.
- **Dependency confusion**: internal package names unclaimed on public registries, fetched by fallback resolution.
- **Install scripts and build plugins** running unreviewed arbitrary code on developer machines and CI.
- **Long-lived cloud keys in CI** and secrets exposed to fork pull-request builds.
- **Scanning without patching capacity**: a dashboard of 4,000 CVEs and no SLA is decoration.
- **Trusting download counts/stars** as vetting; a single burned-out maintainer is a takeover target.
- **Forgetting non-code supply chain**: base images, GitHub Actions, SaaS integrations with repo/production access.

## Interview follow-ups
**Q: What is an SBOM and why generate it in the build?** A: A machine-readable inventory of components, versions, and hashes. Build-generated SBOMs reflect what actually shipped, including transitive deps, so CVE response becomes a query across services instead of manual searching.

**Q: Pinning versus updating — aren't they opposites?** A: No: pin exactly what you tested (lockfile hashes, image digests), and move the pin deliberately and frequently via automated, CI-gated update PRs. Pinning without updating accumulates CVEs; updating without pinning is uncontrolled change.

**Q: How does dependency confusion work?** A: If an internal package name is not reserved publicly and the resolver falls back to the public registry, an attacker publishes a higher version publicly and builds fetch the malicious one. Fix with scoped names, private-only resolution, and registry allowlists.

**Q: What does SLSA/Sigstore add beyond checksums?** A: Provenance and identity: who built the artefact, from which source and builder, signed so deploy-time verification can reject artefacts not produced by your pipeline. Checksums alone only prove bytes match a possibly attacker-supplied hash.

**Q: A transitive dependency is compromised. Walk me through response.** A: Query SBOMs for affected versions, identify running services, rebuild with a clean version, redeploy, rotate secrets those workloads could access, review egress/audit logs for exfiltration, and add the package/version to a blocklist in the private registry.

## Cheat sheet
- SBOM (SPDX/CycloneDX) from the build; CVE response starts as a query, not a search party.
- Pin lockfile hashes, image digests, CI action SHAs; verify Sigstore/SLSA provenance at deploy.
- Private registry mirror + quarantine; scope internal names against dependency confusion/typosquats.
- Automated update PRs with security fast lane; disable/allowlist install scripts.
- CI = production target: OIDC short-lived creds, least privilege, no secrets for fork builds; minimal images, egress limits.
