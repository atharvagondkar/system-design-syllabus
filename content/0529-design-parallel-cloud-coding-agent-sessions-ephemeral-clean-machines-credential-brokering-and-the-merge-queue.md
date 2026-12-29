---
title: 'Design parallel cloud coding-agent sessions: ephemeral clean machines, credential brokering and the merge queue (AWS/GCP/Azure)'
group: 17 · Latest AI systems design
order: 529
---
# Design parallel cloud coding-agent sessions: ephemeral clean machines, credential brokering and the merge queue (AWS/GCP/Azure)

> Claude Code guidance · System Design

## Definition

Parallel cloud coding-agent sessions are a cloud plane in which each task runs on its own ephemeral clean machine with a fresh repository clone, coordinated by a main session that splits work into parallel threads, with credentials brokered short-lived and least-scope per session, and finished work landing through a pull-request merge queue. The security primitive is secret absence: the developer's uncommitted `.env`, SSH keys and personal token are not on the machine, so they cannot leak from it. This is distinct from in-session subagents, which share the session, permission rules and sandbox, and from git worktrees on a laptop, which share the laptop's secrets.

> Evidence note: seed post by Shirin Khosravi Jam, 2026-12-28. Vendor context labelled: the approval study is vendor-run (humans 13.6%, 143/1053; auto mode 89%, 937/1053; planted dangerous prompt, purpose-built env); "cloud keeps secrets safe" as a blanket claim has no public benchmark — the mechanism taught here is credential absence plus brokering, with egress caveats. Parallel orchestration (Claude Code Projects) is beta and plan-gated per the guide, with `claude --cloud` per task as fallback. Hypothetical numbers below are labelled.

## Intuition

Parallelism multiplies everything, including the bad parts. Ten sessions are ten machines that can push as the user, ten sets of connector reach, ten usage meters burning, and ten branches converging on the same files. The naive design — clone the laptop setup into the cloud — imports the laptop's plaintext secrets and approval fatigue at fleet scale. The designed version inverts both: machines start clean and disposable, credentials arrive brokered and expire with the session, network access is limited by default, and the merge queue, not the coordinator's prompt, is where parallel work is serialised safely. Coordinator instructions are requests, not limits — thread-count caps are not enforced by prompting — so concurrency, cost and egress limits live in the control plane, in code.

## How it works / Formal framework

- **Session plane.** One ephemeral machine per task: fresh clone at a pinned commit, task-scoped branch, checkpoint/resume state externalised (structured state, not just transcript), hard TTL and idle reaping, per-session audit log of tool calls, classifier verdicts and pushes. Sessions are cattle: anything not pushed or checkpointed is disposable, and the design says so to users up front.
- **Credential brokering.** No developer secrets on the box. A broker mints short-lived, least-scope credentials per session (repo-scoped push token for one branch pattern, read-only package registry, no production access by default). API keys can be network secrets injected after the request leaves the machine, so the session never holds them. Broker policy is code-reviewed config; every mint is logged with session, scope and expiry. Revocation is session kill plus token expiry, tested, not assumed.
- **Control plane per session.** Hard deny rules checked before the auto-mode classifier; the classifier adjudicates shell, web, external tools, subagent spawns and out-of-project operations, and skips read-only tools and in-project edits — teach that scope, because a design assuming every command is adjudicated has a hole. Sandbox constrains shell write scope and network hosts but is not a security boundary: broad default reads, hooks and MCP servers outside it, unsandboxed retry unless strict mode, no native-Windows sandbox. Know what does not carry over: the user's local autoMode trust does not transfer to cloud, and Project cloud threads do not load repo deny rules or hooks (single-repo cloud sessions do) — therefore CI and review are the common denominator, running identical checks on every session's PR.
- **Egress and merge authority.** Network Limited by default with an allowlist per task class; connectors reachable from a session are enumerated, not discovered. Every thread pushes as the user, so branch protection, required reviews and CODEOWNERS are load-bearing, and the merge queue serialises landing: conflict detection when parallel sessions touch the same files, rebase-and-retest in queue order, speculative merge checks for hot files, and automatic session notification when its base moves. Anything pushed or messaged out is not disposable — egress is the irreversible act, and it is gated accordingly.
- **Concurrency, cost and fairness.** Control-plane caps on parallel threads per user/team/repo, per-session token and wall-clock budgets with admission before spawn, queueing with backpressure instead of unbounded fan-out, and per-tenant isolation so one runaway coordinator cannot starve shared model capacity. Cost per merged PR, not per session, is the unit metric.
- **Testing the approval plane.** Seed dangerous actions into sessions (the vendor study's method: planted prompt, measured catch) and report per-layer catch rates; red-team the classifier and broker scopes as production surfaces, because monitor injection and multi-agent coverage gaps are documented attack classes in Anthropic's own red-teaming write-ups (vendor-published).

$$ \text{blast radius} \approx \text{sessions} \times \text{credential scope} \times \text{egress reach} \qquad \text{parallelism is safe only if scope and reach shrink as sessions grow} $$

## Diagram

```text
Coordinator session (splits work; prompts are requests, not limits)
    |  control plane: caps, budgets, admission (in code)
    v
+-------------+  +-------------+  +-------------+
| Session A   |  | Session B   |  | Session C   |   ephemeral clean machines
| fresh clone |  | fresh clone |  | fresh clone |   no dev secrets present
| deny->class.|  | deny->class.|  | deny->class.|   sandbox (not a boundary)
| brokered tok|  | brokered tok|  | brokered tok|   network Limited default
+------+------+  +------+------+  +------+------+
       | PR (push-as-user, branch protection) |
       v                v                v
        Merge queue: conflict detect, rebase+retest, serialise
                        |
              CI identical checks + test-diff flag
                        |
              risk-scaled review 0/1/2 --> merge
Audit: per-session tool calls, verdicts, mints, pushes; seeded-danger tests
```

## Worked example

Hypothetical numbers, labelled as such: a team runs 50 parallel sessions a day across 12 engineers. Each session gets a brokered token scoped to its branch pattern with a two-hour expiry (hypothetical), network allowlisted to package registries and docs, and a per-session budget cap. The merge queue processes a hypothetical 38 PRs a day; conflict rate is 14% of PRs, mostly two hot files, so the coordinator is taught (via control-plane file-lock hints, not prompt pleading) to serialise tasks touching them. Seeded-danger testing plants 100 dangerous actions across sessions (hypothetical): deny rules catch 41, classifier catches 52 of the rest, sandbox/egress limits contain 5, and 2 reach PR stage where review catches them — reported per layer, prompting a new deny rule for the repeated miss class. Cost per merged PR is tracked and falls as conflict-driven rework drops. All figures invented; the anchor numbers remain vendor-run (13.6% 143/1053 humans, 89% 937/1053 auto, planted prompt, purpose-built env) and the architecture — absence, brokering, queue, common-denominator CI — is the transferable part.

## Deployment — AWS/GCP/Azure

- **AWS:** ephemeral session workers on ECS/Fargate or EKS with per-session task roles; credential broker issuing short-lived STS sessions scoped by policy; Secrets Manager for broker-held keys with network-injection via egress proxy; SQS for spawn/merge queues; S3 for checkpoints and audit logs; VPC egress controls and PrivateLink for allowlisted endpoints. Verify current service specifics before committing.
- **GCP:** Cloud Run jobs or GKE pods per session with workload identity; broker minting short-lived service-account tokens with IAM conditions; Secret Manager; Pub/Sub queues; Cloud Storage checkpoints; VPC Service Controls and egress firewall rules for the allowlist. Verify current service specifics before committing.
- **Azure:** Container Apps jobs or AKS pods per session with managed identity; broker issuing scoped, expiring tokens via Entra ID; Key Vault for held secrets; Service Bus queues; Blob Storage checkpoints; Azure Firewall / NSG egress allowlists. Verify current service specifics before committing.
- **Cross-cloud:** keep broker policy, deny-rule sets, classifier configuration, merge-queue semantics and seeded-danger tests portable and identical per cloud; managed agent runtimes must not silently change credential scope, network defaults or which repo controls load — the carry-over gaps are exactly where incidents breed.

## Comparisons & trade-offs

| Topology | Secret exposure | Parallelism | Weak point |
|---|---|---|---|
| Laptop + worktrees | Full dev secrets | Low | Approval fatigue, one machine |
| In-session subagents | Shared session scope | Medium | Shared permissions/sandbox |
| Cloud sessions, copied creds | Secrets replicated | High | Leak surface multiplies |
| Cloud sessions, brokered + queue | Absent by default | High | Egress, merge conflicts, cost |

## Failure modes & traps

- Copying laptop credentials into cloud sessions for convenience — absence was the whole point.
- Assuming Project threads load repo deny rules/hooks; they do not — CI must be the common denominator.
- Coordinator prompt as the concurrency limit; caps belong in the control plane.
- Push-as-user without branch protection and CODEOWNERS, so parallel sessions merge their own work.
- Treating the sandbox as a security boundary in the threat model; docs say it is not.
- Quoting vendor-run 89% (937/1053, planted, purpose-built) as the fleet's measured safety.

## Mastery check

- Threat-model egress for ten parallel sessions: credentials, connectors, push authority, merge path.
- Specify broker scopes and expiry per task class, and the revocation test.
- Design merge-queue conflict handling for two hot files under 50 sessions a day.
- List what does not carry over from local to cloud sessions, and which layer compensates.

## Sources

- Shirin Khosravi Jam, 2026-12-28, https://lnkd.in/p/d2xSkY3W (seed; study vendor-run 13.6% 143/1053 vs 89% 937/1053, planted prompt, purpose-built env)
- Lydia Hallie (Anthropic, Claude Code team), Rethinking Claude Code best practices, https://claude.dev/blog/rethinking-claude-code-best-practices/
- Anthropic Engineering, How we built Claude Code auto mode, https://www.anthropic.com/engineering/claude-code-auto-mode
- Claude Code docs, sandboxing, https://code.claude.com/docs/en/sandboxing
- Claude Code docs, subagents, https://code.claude.com/docs/en/sub-agents
