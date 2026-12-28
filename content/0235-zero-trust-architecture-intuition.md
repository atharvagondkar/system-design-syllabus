---
title: Zero-trust architecture intuition
group: 11 · Security & privacy
order: 235
---
# Zero-trust architecture intuition

## Definition
Zero-trust architecture is a security model that grants no implicit trust based on network location: every request — user to application, service to service, device to resource — is authenticated, authorised, and encrypted as if it originated on an open network. NIST SP 800-207 frames it around identity, device posture, and policy evaluated per request, replacing the castle-and-moat model where being inside the corporate LAN or VPN conferred broad access. 'Never trust, always verify' is the slogan; the engineering content is identity-aware proxies, mutual TLS between services, short-lived credentials, and least-privilege authorisation enforced close to each resource.

## Intuition
The old model assumed attackers were outside and employees inside, so one phished VPN credential or one compromised laptop became lateral movement across a flat network. Zero trust assumes breach: the network is hostile everywhere, so each hop must prove who it is and what it may do. Google's BeyondCorp is the reference deployment — employees access internal apps from any network through an identity-aware proxy checking user, device certificate, and context, with no privileged LAN at all.

## Diagram

```
[User/device] --> [Identity-aware proxy: verify every request]
[Service] <==mTLS + short-lived creds==> [Service]  (no trusted network)
```

## How it works / Formal theory
**Building blocks.** (1) Strong identity: phishing-resistant MFA/passkeys for humans; workload identity (SPIFFE/SPIRE, cloud IAM roles, Kubernetes service accounts projected as short-lived tokens) for services — no shared static API keys. (2) Device posture: managed-device certificates, disk encryption, OS patch level, EDR presence, evaluated at access time. (3) Policy engine and enforcement points: an identity-aware proxy / API gateway / service-mesh sidecar intercepts each request, checks policy (who, what device, what resource, what context — time, geography, risk score), and only then forwards. Policy as code (OPA/Rego, Cedar) keeps decisions versioned and testable. (4) Micro-segmentation: services accept connections only from authorised identities via mTLS, so a compromised frontend cannot talk directly to the payments database. (5) Short-lived, narrowly scoped credentials: tokens living minutes to an hour, scoped to audience and action, so theft has a small window. (6) Continuous verification: session risk re-evaluated on sensitive actions (step-up authentication for exporting data or changing payout details), not only at login.

**Decision maths.** Traditional VPN: one authentication grants reachability to potentially thousands of internal hosts — blast radius ≈ network size. Zero trust: each request is authorised for one resource, so a stolen session token's value is bounded by its scope and TTL. If tokens live 15 minutes instead of 12 hours, the exploitation window shrinks 48x; audience-scoping means a token for the wiki cannot be replayed against the billing API at all.

**Migration path.** Inventory applications and data flows; put identity-aware access in front of the highest-value apps first; issue workload identities and enable mTLS in permissive (log-only) mode, then enforce; segment databases behind service identities; retire VPN paths application by application. It is a multi-quarter programme, not a product purchase — vendors sell components, the architecture is yours.

## Worked example
Hypothetical: a 2,000-employee company replaces VPN access to 60 internal apps. Phase 1: SSO with passkeys and device certificates; identity-aware proxy in front of all 60 apps; policy allows finance apps only from managed devices with current OS, read-only from unmanaged. Phase 2: service-to-service mTLS via mesh sidecars, SPIFFE identities per workload, database security groups accept only the owning service's identity. Phase 3: VPN decommissioned except break-glass. Expected effect, stated as a model not a promise: a phished password alone now yields nothing (passkey + device cert required); a compromised web server can reach only the APIs its identity is authorised for — say 3 downstream services instead of a /16 network of 65,000 addresses. Costs: proxy latency adds single-digit milliseconds in-region; policy authoring and device enrolment are the real project, roughly two quarters for a small platform team.

## Comparisons & trade-offs
| Model | Trust basis | Lateral movement | User friction | Operational cost |
|---|---|---|---|---|
| Perimeter/VPN | Network location | Easy once inside | VPN connect, split-tunnel pain | Low initially, breach-prone |
| Zero trust (identity-aware proxy) | User + device + context per request | Bounded by policy per app | SSO, mostly invisible | Policy/device management |
| mTLS service mesh | Workload identity per hop | Bounded by service authorisation | None for users | Cert lifecycle, sidecar overhead |
| Full zero trust (both + micro-segmentation) | Identity everywhere | Minimal; assume-breach contained | Step-up only for sensitive actions | Highest; platform team required |

## Failure modes & traps
- **Buying a 'zero trust product'** and declaring victory while service-to-service traffic remains unauthenticated on a flat network.
- **Trusting IP allowlists as identity** — cloud NATs and shared egress make IPs weak, spoofable context at best.
- **Long-lived tokens** (30-day sessions, static API keys) recreating the VPN credential problem in a new shape.
- **Policy in the proxy only**, with direct-to-origin paths still open; enforcement must be unavoidable, origins accept only proxy/mesh identities.
- **Ignoring break-glass**: identity provider outage must not lock out incident response; design audited emergency access.
- **Device posture as a one-time check** at enrolment rather than per-access evaluation.

## Interview follow-ups
**Q: Is zero trust just removing the VPN?** A: No. Removing VPN without per-request identity, device, and policy checks just exposes apps. The substance is authenticated, authorised, encrypted access to each resource, plus workload identity east-west; VPN removal is a consequence.

**Q: How do services authenticate without shared secrets?** A: Workload identity: the platform attests the workload (SPIFFE/SPIRE, cloud metadata, projected service-account tokens) and issues short-lived certificates/tokens; mTLS then authenticates both ends of every hop.

**Q: What happens when the identity provider is down?** A: Cached policy and existing short-lived tokens keep current sessions working briefly; new access fails closed for sensitive apps. Break-glass accounts with hardware keys and heavy auditing cover incident response.

**Q: Where does authorisation live — proxy or service?** A: Both: coarse policy (who/device/context) at the proxy or mesh, fine-grained object-level authorisation in the service that owns the data. The proxy cannot know whether user A owns invoice 123.

**Q: How do you start without boiling the ocean?** A: Inventory flows, front the highest-value apps with identity-aware access, issue workload identities in log-only mode, enforce mTLS service by service, and retire network paths as coverage grows.

## Deep dive — derivations, edge cases and decision rules

**Blast radius as a graph problem.** Model the estate as a directed graph whose vertices are identities (users, devices, workloads) and resources, with an edge wherever policy permits access. Under a flat VPN, one compromised credential reaches essentially every vertex, so expected exposure scales with estate size $N$. Under per-resource authorisation, exposure from identity $i$ is its out-degree $d_i$, and the quantity to minimise is not average degree but the tail: a single over-privileged automation identity with $d_i = 400$ dominates the risk of four hundred identities with $d_i = 1$. If compromise probability per identity per year is $p$ and damage per reachable resource is roughly uniform, expected annual exposure is:

$$E[\text{exposure}] = p \sum_i d_i = p \, |E|$$

where $|E|$ is the total number of permitted identity-to-resource edges. This reframes migration progress: deleting stale group memberships and unused service permissions reduces $|E|$ directly, whereas adding another inspection layer on the same edges does not. Token lifetime enters multiplicatively through the exploitation window. If a stolen token is usable for $T$ minutes and an attacker needs a Poisson process of rate $\lambda$ attempts to find a valuable action, the probability of at least one success before expiry is $1 - e^{-\lambda T}$, approximately $\lambda T$ when $\lambda T$ is small. Halving $T$ therefore roughly halves success probability in the small-$\lambda T$ regime, but yields little once $\lambda T \gg 1$, which is why audience scoping (removing edges) beats ever-shorter lifetimes past a point.

**Hypothetical second example.** Consider a hypothetical 450-person insurer with 18 internal applications and 120 workloads. Suppose policy review finds 9,600 permitted edges, mostly inherited group grants, and average token lifetime of 8 hours. Cutting inherited grants to least privilege reduces edges to 2,400, a 4x exposure reduction at constant $p$. Shortening tokens to 30 minutes cuts $T$ by 16x. Sensitivity check: if the attacker attempt rate doubles (better tooling, faster exfiltration), the token change still dominates because $1 - e^{-\lambda T}$ stays in the near-linear region at $T = 0.5$ hours for plausible $\lambda$, whereas if edge count doubles back through grant creep, exposure doubles exactly and silently. The lesson is to monitor $|E|$ growth as a first-class metric, alerting on new edges to sensitive resources the way one alerts on error rates.

**Edge cases beyond the usual list.** Revocation lag: disabling a user in the identity provider does not retract already-issued tokens unless enforcement points check a revocation list or token version, so offboarding latency equals maximum token lifetime. Clock skew makes short-lived certificates fail spuriously, tempting teams to widen validity windows and quietly re-expand $T$. Confused-deputy flows arise when a low-privilege service can ask a high-privilege service to act on attacker-supplied identifiers; mTLS authenticates the caller, not the intent. Bootstrap attestation can be spoofed if workload identity rests on metadata endpoints reachable by any process on the host. Finally, policy engines are themselves availability-critical: failing open during an outage re-creates the perimeter model exactly when attackers may be probing.

**Decision rules.** If a resource is reachable from many identities but used by few, then remove edges before buying inspection tooling, because exposure is linear in $|E|$. If $\lambda T$ is already small, then spend effort on scoping and step-up checks for irreversible actions rather than shortening $T$ further, because returns diminish exponentially. If the policy engine cannot meet the availability target of the applications behind it, then cache signed policy bundles at enforcement points with bounded staleness, because a fail-open fallback is worse than minutes-old policy. If a workload cannot be attested by the platform, then isolate it behind a gateway with explicit allowlists, because self-asserted identity is no identity. If group membership drives most edges, then expire memberships by default and require re-justification, because grant creep is the sensitivity term that doubles silently.

### Sources
- [NIST SP 800-207, Zero Trust Architecture](https://www.nist.gov/publications/zero-trust-architecture)
- [RFC 8705, OAuth 2.0 Mutual-TLS Client Authentication and Certificate-Bound Access Tokens](https://www.rfc-editor.org/rfc/rfc8705)

## Cheat sheet
- No trust from network location; authenticate + authorise + encrypt every request (NIST SP 800-207).
- Humans: passkeys/MFA + device certs/posture; workloads: SPIFFE/cloud identity, mTLS, no static keys.
- Policy engine + enforcement at proxy/mesh; origins accept only those identities.
- Short-lived, audience-scoped tokens; step-up auth for sensitive actions.
- BeyondCorp is the reference; migration is phased, break-glass access is mandatory.
