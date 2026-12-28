---
title: 'Policy placement architecture: trusted policy plane, tighten-only repo config, fail-closed enforcement'
group: 17 · Latest AI systems design
order: 508
---
# Policy placement architecture: trusted policy plane, tighten-only repo config, fail-closed enforcement

> 17.3 Agent harness, context & memory engineering

## Definition

Policy placement architecture is the system design that guarantees configuration inside an agent's trust boundary cannot widen the sandbox, network or tool permissions enforced on it. The rule, from Hamza Abili's OpenCode sandbox work, is that trusted policy lives outside the workspace and repo config may only tighten. At system scale this becomes a policy plane: a versioned, signed policy service (or managed settings distribution) holding platform and organisation ceilings; user settings as a second trusted layer; repo config treated as untrusted input that can only intersect; and enforcement points in every harness instance evaluating effective permission as the intersection of layers, failing closed when policy or sandbox creation fails. Kian Boon Teng's governed-autonomy framing adds the enterprise requirements around it: event stream with checkpoints, recovery, outcome rubrics and human approval, so any run can be reconstructed — who granted what, which policy version decided, what the agent touched.

> Evidence note: built from public LinkedIn posts paraphrased 2026-12-29; post/study claims are author-reported, vendor defaults change fast — re-verify against primary docs.

## Intuition

Design it like privilege separation in an operating system, because that is what it is. The workspace is userland: arbitrary code, arbitrary config, possibly hostile. The policy plane is the kernel: small, versioned, auditable, and not writable from userland. Every capability request crosses from userland to kernel — file write, network egress, tool invocation, credential use — and the kernel answers from policy it holds, not from files the workspace supplied. Distribution matters as much as semantics: policy must reach thousands of developer machines and CI runners, update without breaking in-flight runs, and roll back when a bad policy ships. That means signed, versioned policy bundles, staged rollout with denial-rate monitoring, and a local cache with a staleness bound beyond which the harness fails closed rather than running on ancient policy. The audit trail is the other half: every decision records policy version and deciding layer, streamed to a store the workspace cannot edit.

## How it works / Formal framework

- **Policy plane.** Authoring, review and signing of platform/org policy; versioned bundles; staged rollout by cohort with denial-rate and task-success guardrails; rollback as a first-class operation. Managed settings users and repos cannot override.
- **Layered evaluation at the edge.** Harness instances evaluate platform ∩ org ∩ user ∩ repo ∩ session locally for latency, from signed cached bundles with TTL. Repo layer can only intersect further; widening requests are ignored and logged with the requesting config's hash.
- **Enforcement points.** Shell sandbox (Bubblewrap/Seatbelt/container), file-tool guard, MCP gateway with per-server grants, egress proxy/allowlist, credential broker issuing short-lived scoped tokens. Each states its boundary; gaps are documented, not implied away.
- **Fail-closed semantics.** Policy fetch failure beyond staleness bound, signature failure, sandbox creation failure: deny and surface. Availability is protected by caching and staged rollout, never by failing open.
- **Evidence chain.** Append-only decision log (action, layer, policy version, actor, outcome) shipped off-box; checkpoints and event stream per run for reconstruction; kill switch per agent, cohort and capability from the policy plane.

The quantitative spine of the decision is:

$$\text{effective}=\bigcap_{\text{layers}}\text{policy}_{\text{layer}}\qquad\text{staleness}\le\text{TTL}\ \lor\ \text{fail closed}\qquad\text{decision}\rightarrow(\text{policy version},\text{layer},\text{actor})$$

Three invariants carry the design: intersection semantics (no widening path), bounded staleness with fail-closed expiry (no ancient policy), and attributable decisions (every answer names its policy version and layer). Violate any one and the architecture is a diagram, not a control.

## Diagram

```text
Policy plane: author, sign, version, roll out
        |
        v
Signed bundle distribution + local cache (TTL)
        |
        v
Harness edge: intersection evaluation
        |
        v
Enforcement: sandbox, egress, MCP gateway, credentials
        |
        v
Evidence chain: decision log + checkpoints
```

## Worked example

Hypothetical worked example (illustrative numbers only). A company runs coding agents on 2,000 developer machines and in CI. Platform policy caps writes to the workspace, denies network except an allowlist of package registries, and forbids credential-path reads. A security team pushes policy v47 adding a newly disclosed exfiltration domain to the deny list and tightening MCP grants. Bundles roll out to 5% of machines; denial rate rises 0.3 points (expected) with no task-success drop, then 50%, then 100% within a day. During rollout, a malicious repo config requesting network-to-anywhere and home-directory writes is opened on 14 machines: intersection evaluation ignores both widenings, logs the config hash, and the SOC sees a single campaign rather than 14 incidents. One CI runner cannot fetch policy for 9 hours, exceeds its 4-hour staleness bound, and fails closed — jobs queue rather than run on stale policy, an availability cost the team accepted in design review and priced against the alternative. Reconstruction drill: given a run ID, the team produces policy version, every gate decision and the exact egress attempts in under ten minutes. That drill, repeated quarterly, is the architecture's real SLA.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Central policy plane + edge evaluation | Consistent, auditable, revocable fleet-wide | Distribution and rollout engineering | Enterprise / multi-team fleets |
| Local settings only | Simple, offline-friendly | No fleet guarantee; drift; repo widening risk | Individual developers |
| Server-side agent execution | Policy and sandbox in your cloud; strongest control | Latency, repo/data residency, cost | Regulated or untrusted-code workloads |
| Policy as prompt/instructions | Zero infrastructure | Advisory only; injection defeats it | Never as a control |

## Failure modes & traps

- Union merge anywhere in the stack, including 'convenience' allowlist additions from repo or project config.
- Fail-open on policy fetch or sandbox failure, converting an outage into a security incident.
- Unsigned or unversioned policy: decisions cannot be attributed, rollbacks cannot be targeted.
- Decision logs stored only inside the workspace, editable by the thing they audit.
- Egress control forgotten: file boundaries without network boundaries still exfiltrate via allowed tools.

## Interview follow-ups

**1. How do you guarantee customer repo config cannot widen your platform's permissions?**
Intersection semantics across trust layers, signed policy outside the workspace, tighten-only repo layer, fail-closed enforcement, widening attempts logged with config hash — plus negative tests in CI.

**2. Policy service is down. What happens to running agents?**
Cached bundles serve until the staleness bound; in-flight runs finish under their starting policy version; new runs fail closed past TTL. Availability is bought with cache design, not fail-open.

**3. How do you roll out a tightening policy without breaking the fleet?**
Staged cohorts, denial-rate and task-success guardrails, automatic halt/rollback, and a pre-announced exception path through the trusted layer.

**4. Where do credentials live in this architecture?**
In a broker issuing short-lived, scoped tokens per run/tool; never ambient in HOME/env, never readable by the agent as files.

**5. What evidence reconstructs a run for a regulator?**
Run event stream with checkpoints, policy version per decision, gate outcomes, tool calls, egress attempts and human approvals — from an append-only store outside the workspace.

## Mastery check

- Specify policy bundle signing, distribution, TTL and staged rollout with guardrails.
- Define intersection semantics per capability and the widening-attempt log format.
- Place enforcement points (sandbox, egress, MCP, credentials) and state each boundary.
- Run a reconstruction drill from run ID to full decision evidence.

## Sources

- Hamza Abili, OpenCode sandbox plugin: policy outside workspace, tighten-only repo config, fail-closed — https://www.linkedin.com/posts/hamzaabili_github-hamza-abiliopencode-sandbox-opencode-activity-7539606075746983937-Fezl
- Kian Boon Teng, governed autonomy: checkpoints, recovery, rubrics, human approval — https://www.linkedin.com/posts/kian-boon-teng-7aa84933_artificialintelligence-ai-enterpriseai-activity-7461337707206688769-lA8p
- Orlando Agostinho, sandbox vs approval as separate controls — https://www.linkedin.com/posts/oagostinho_a-sandbox-is-not-an-approval-one-sets-the-activity-7504821309399441408-XKFq
- Creator posts above are starting points, not authority: re-verify fast-changing vendor, protocol and pricing claims against primary documentation, and treat reported numbers as author claims until replicated.
