---
title: 'Sandbox, approval and permission planes: separating boundary, judgement and rules at system scale'
group: 17 · Latest AI systems design
order: 509
---
# Sandbox, approval and permission planes: separating boundary, judgement and rules at system scale

> 17.3 Agent harness, context & memory engineering

## Definition

Sandbox, approval and permission are three control planes with different enforcement locations, latencies and failure modes, and agent platform design goes wrong when they are collapsed into one 'safety' layer. The sandbox plane is kernel/container-enforced reach: files, network, processes — evaluated by the OS on every syscall, failing closed, indifferent to the model's intent. The permission plane is harness-evaluated rules (allow/ask/deny per tool, path and pattern) — expressive, versioned as policy, but in-process and therefore only as strong as its mediation coverage. The approval plane is human judgement — scarce, fatigable, and the only plane that can decide genuinely ambiguous cases. Orlando Agostinho's Codex distinction (sandbox sets the boundary, approval decides when to ask before crossing), Shailesh Zope's permission-gate trace, and Hamza Abili's sandbox plugin with stated non-boundaries are the three planes observed in the wild; this lesson designs them as one system.

> Evidence note: built from public LinkedIn posts paraphrased 2026-12-29; post/study claims are author-reported, vendor defaults change fast — re-verify against primary docs.

## Intuition

Each plane answers a different question. Sandbox: what can this process touch even if everything above it is compromised? Permission: what should this agent do routinely, never, or only with judgement? Approval: who decides this specific ambiguous case, with what evidence, in what time? System design assigns every threat to the lowest plane that can carry it — credential reads and exfiltration to the sandbox/egress plane, routine-versus-forbidden tool use to permission rules, irreversible or outward actions to approval — because lower planes are cheaper per decision, faster, and do not fatigue. The planes also scale differently: sandbox enforcement is per-machine kernel work, permission evaluation is local policy lookup, approval is a human queue with staffing, SLAs and audit. Conflating them produces the two classic failures: approval queues drowning in routine prompts (judgement plane doing the rules plane's job) and wide boundaries justified by prompts (judgement plane pretending to be the boundary plane).

## How it works / Formal framework

- **Sandbox plane.** Per-run isolation: workspace-write boundary, credential paths denied, network default-deny with egress allowlist, synthetic HOME, resource limits. Technology by platform (Seatbelt, Bubblewrap, containers, microVMs for untrusted code); creation failure fails closed.
- **Permission plane.** Versioned allow/ask/deny policy evaluated in the harness and MCP gateway; guarded path classes; tool grants per server; monotonic layering so repo config only tightens. Decisions logged with rule and policy version.
- **Approval plane.** Risk-tiered queues: inline approval for interactive sessions, async approval with SLA for fleet/CI runs; prompts carry exact action, diff/destination and evidence; scoped grants (once/session/pattern) with expiry; fatigue metrics as platform SLOs.
- **Plane interactions.** Ask outcomes feed rule tuning (repeated identical approvals become allow rules via trusted-layer change, never auto-learned from repo input); sandbox denials are never approvable inline — widening goes through policy, not a prompt.
- **Fleet operations.** Policy rollout with denial guardrails, approval-queue staffing models, kill switches per plane (revoke network, freeze approvals, halt agents), and reconstruction from the joint decision log.

The quantitative spine of the decision is:

$$\text{decisions/day}=\text{sandbox (kernel, unbounded)}+\text{rules (local, cheap)}+\text{approvals (human, scarce)}\qquad\text{design goal: push volume down-plane}$$

Capacity planning is plane assignment: every decision pushed from approval to rules, or rules to boundary, removes human latency and fatigue from the critical path. The approval queue's size and approve rate are architecture metrics, not UX trivia.

## Diagram

```text
Sandbox plane: kernel boundary, egress, resources
        |
        v
Permission plane: allow / ask / deny policy
        |
        v
Approval plane: human judgement, scoped grants
        |
        v
Joint decision log + fatigue metrics
        |
        v
Kill switches per plane
```

## Worked example

Hypothetical worked example (illustrative numbers only). An agent platform serves 500 engineers running roughly 3,000 agent sessions a day. In v1, approvals carry the safety story: 41,000 prompts a day, 99% approved, median decision under a second — the judgement plane has collapsed, and a secrets-read incident occurs inside the wide boundary without any prompt at all. The redesign assigns planes properly. Sandbox: workspace-write, credential paths denied, network allowlist only. Permission: auto-allow reads/tests/builds in-boundary, deny credential patterns and guarded-path writes, ask for pushes, deletes, egress exceptions. Approval: only the ask class, with diff/destination evidence and scoped grants. Prompts fall to about 1,800 a day (roughly 0.6 per session), approve rate to 88%, median decision 7 seconds; the secrets-read case is blocked at the boundary in the control suite; sandbox denials attempted via prompt escalation are refused by design and routed to policy change. Staffing the async approval queue for CI runs takes two reviewers on rotation instead of an unstaffed channel everyone ignores. The numbers are illustrative; the mechanism — volume pushed down-plane until human judgement is real again — is the design.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Approval-centric | Simple to build, demos well | Fatigue collapse; boundary wide; unstaffable at scale | Prototypes only |
| Three planes, volume pushed down | Bounded worst case, real judgement, auditable | Sandbox + policy + queue engineering | Production agent platforms |
| Sandbox-only (no rules/approval) | Strong boundary, zero friction inside | Destructive in-workspace actions unjudged | Disposable workspaces with VCS safety |
| Rules-only (no sandbox) | Portable, expressive | Shell escape bypasses mediation | No-shell, governed-tool agents |

## Failure modes & traps

- Making sandbox denials approvable inline, letting a prompt widen the boundary the kernel just enforced.
- Auto-learning allow rules from approval history without trusted-layer review — attackers train the system.
- Approval prompts without exact action/evidence, producing uninformed yeses that audit cannot defend.
- No per-plane kill switch: incident response cannot revoke network without killing every agent.
- Fatigue metrics unmonitored, so judgement-plane collapse is discovered by an incident, not a dashboard.

## Interview follow-ups

**1. Design the control planes for an enterprise coding agent. What runs without asking, what needs approval, what is blocked outright?**
In-boundary routine work auto-allows; irreversible/outward actions ask with evidence; credential reads, unapproved egress and policy widening block at boundary/rules. Evidence chain reconstructs any run.

**2. How do you size the approval operation?**
From ask-class volume after down-plane pushing: prompts/session, decision time, SLA by risk tier, reviewer rotation — with fatigue metrics as SLOs.

**3. A sandbox denial blocks a legitimate task. What is the path?**
Policy change through the trusted layer with owner and expiry, or a scoped session grant where the plane allows — never an inline prompt overriding the kernel.

**4. How do planes interact during an incident?**
Kill switches per plane: revoke egress (sandbox), tighten rules (permission), freeze approvals (judgement), halt cohorts — independently, with the decision log as evidence.

**5. What breaks first at 10x sessions?**
Approval queue and policy-rollout blast radius; sandbox and rules scale locally. Design queue tiering and staged rollout before they bind.

## Mastery check

- Assign ten threats/actions to planes and defend each assignment.
- Specify sandbox, permission and approval plane interfaces and their joint log schema.
- Size an approval operation from ask-class volume with fatigue SLOs.
- Design per-plane kill switches and an incident runbook.

## Sources

- Orlando Agostinho, sandbox is not an approval — https://www.linkedin.com/posts/oagostinho_a-sandbox-is-not-an-approval-one-sets-the-activity-7504821309399441408-XKFq
- Shailesh Zope, permission gate in a Claude Code trace — https://www.linkedin.com/posts/shailesh-zope-264a3076_claudecode-agenticai-harnessengineering-activity-7503188817290543104-bE6B
- Hamza Abili, OpenCode sandbox plugin and stated non-boundaries — https://www.linkedin.com/posts/hamzaabili_github-hamza-abiliopencode-sandbox-opencode-activity-7539606075746983937-Fezl
- Kian Boon Teng, governed autonomy and reconstruction — https://www.linkedin.com/posts/kian-boon-teng-7aa84933_artificialintelligence-ai-enterpriseai-activity-7461337707206688769-lA8p
- Creator posts above are starting points, not authority: re-verify fast-changing vendor, protocol and pricing claims against primary documentation, and treat reported numbers as author claims until replicated.
