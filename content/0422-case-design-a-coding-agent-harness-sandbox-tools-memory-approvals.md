---
title: Case: design a coding-agent harness (sandbox, tools, memory, approvals)
group: 17 · Latest AI systems design
order: 422
---
# Case: design a coding-agent harness (sandbox, tools, memory, approvals)

> 17.9 Latest AI case playbooks · Priority P1

## Prompt and objective

Design a coding-agent harness used by 5,000 engineers: the agent reads a repo, plans, edits files, runs tests and shell commands, and opens pull requests — inside a sandbox, with human approvals for risky actions, memory across sessions, and full audit. Constraints: no production credentials ever reachable, p95 step latency dominated by model calls, cost ceiling per task, and every action attributable (hypothetical scale).

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| coding task        |     | harness + sandbox  |     | patch + tests      |
|                    | --> | + tools            | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- human approval ----+
```

## Clarifying questions to ask first

- Autonomy level: suggest-only, edit-with-approval, or autonomous PRs with review at merge?
- Repo sizes and languages; monorepo or many repos; build/test times?
- What may the agent run: arbitrary shell, allowlisted commands, network egress to package registries?
- Secrets policy: which credentials exist in dev environments and how are they brokered?
- Data boundary: hosted model allowed on source code, or self-hosted only?

## Structure of the answer

Five components: orchestrator (agent loop, planning, budgets), tool layer (file read/edit, search, shell, git, test runner — each a typed, permissioned tool), sandbox (ephemeral isolated workspace per task), memory (repo index, session state, long-term learnings), and control plane (approvals, policy, audit, evals). The design centre: the model proposes, the harness disposes — every effect passes through policy checks the model cannot talk its way around.

## Quantified model solution

Sandbox: one microVM/container per task (Firecracker/gVisor-class isolation), repo cloned at a pinned commit into an overlay filesystem, CPU/memory/time limits (e.g. 4 vCPU, 16 GB, 30 min wall clock), egress denied except an allowlist proxy for package registries and docs, no cloud metadata endpoint, credentials injected as short-lived scoped tokens (git push to a bot branch only, 15-minute TTL). Snapshots let a paused task resume; teardown destroys the overlay, keeping only the diff, logs and trace.

Tools are narrow and typed: `read_file(path, range)`, `apply_patch(diff)`, `search(pattern)`, `run_tests(target)`, `shell(cmd)` behind policy. Patch-based edits beat full-file rewrites for reviewability and token cost. Context management: repo map (symbol index + file tree summaries), retrieval over code chunks, and compaction when the transcript approaches the window — keep the plan, open hypotheses and failing test output; drop raw file dumps. Hypothetical budget: 200k-token context, task ceiling $2–5 of model spend, max 60 tool steps, loop detection on repeated identical calls.

Approvals: risk-tiered. Read/search/test = auto. Edits inside the sandbox = auto (nothing leaves). Push branch, open PR, install packages, any network write, touching CI config or migrations = human approval with a rendered diff and the agent's stated reason. Approval fatigue is a security bug: batch low-risk items, show risk-relevant excerpts, and measure approval rate — if humans approve >98% blindly, the tiering is wrong.

Memory: three scopes — task state (plan, scratchpad), repo memory (conventions, build commands, flaky tests, learned from merged PRs and corrections), user preferences. Repo memory is written only from verified outcomes (merged PR, human correction), never from the agent's own unverified claims, and is itself reviewable in version control.

Verification loop: after edits, run targeted tests (tests covering changed files via coverage map), then lint/typecheck; feed failures back for at most N repair iterations. The PR description includes plan, diff summary, test evidence and residual risks. Evals: a benchmark suite of historical issues with known fixes (SWE-bench-style, internal), run on every harness/model change; online metrics: PR merge rate, review-comment rate, revert rate, cost per merged PR.

## Two alternates, and when each wins

**IDE-embedded assistant** (agent in the developer's environment): wins for interactive pair-programming and zero sandbox ops; loses on isolation, audit and unattended batch tasks. **Cloud autonomous agent** (this design): wins for ticket-to-PR automation, migrations and parallel attempts (best-of-k with test-based selection); costs sandbox infrastructure and stricter policy. Many orgs run both, sharing the tool/policy layer.

## Scaling and cloud mapping

Sandbox fleet is the scaling unit: warm pools of pre-cloned images per major repo cut start latency from minutes to seconds. AWS: Firecracker on EC2/bare metal or EKS with Kata, S3 for artifacts, Bedrock/self-hosted models. GCP: GKE Sandbox (gVisor), Artifact Registry, Gemini Enterprise Agent Platform (formerly Vertex AI). Azure: AKS with Kata/confidential containers, Azure OpenAI in Microsoft Foundry. Keep the policy engine and audit log in your control plane regardless of cloud; emit OpenTelemetry traces per step for the eval platform.

## Traps

Shell access with real credentials; prompt-injection via issue text, README or test output steering the agent (treat all repo content as untrusted data, never instructions); approving on diffs too large to review; memory poisoning from unverified writes; test suites the agent can edit to pass (protect test files or require approval); infinite repair loops burning budget; no kill switch per agent version.

## Interview follow-ups

**Q: The agent deletes files outside the repo. Prevention?** A: Sandbox filesystem is the boundary — overlay only, no host mounts, syscall filtering; policy denies destructive shell patterns as defence in depth, not as the primary control.

**Q: How do you stop it gaming tests?** A: Hold-out tests it cannot see, diff checks flagging test edits, mutation/coverage checks on changed code, human review at merge regardless.

**Q: Parallel attempts worth it?** A: For hard tasks, best-of-4 with test-based selection raises success materially at ~4× cost; route by task difficulty estimate, not uniformly.

**Q: A malicious dependency script runs during install.** A: Egress allowlist, install in sandbox with no credentials, lockfile pinning, script execution disabled where the ecosystem allows.

**Q: Measure whether it actually helps.** A: Merge rate, cycle time ticket→merge, revert rate, reviewer effort — versus a control group, not raw PR count.

Capacity planning (hypothetical): 5,000 engineers × 2 tasks/day = 10k tasks; average 12 minutes sandbox life → ~200 concurrent sandboxes at peak with a 3× burst factor. At 4 vCPU/16 GB each that is 800 vCPU of fleet — small; the binding constraints are model rate limits and test-suite CPU, so schedule tasks with a fair-share queue per team and cache build artifacts keyed by commit + lockfile hash to avoid recompiling the world per task. Warm pools per top-20 repos (pre-cloned, dependencies installed) cut time-to-first-edit from minutes to under 30 seconds, which matters more for adoption than raw task throughput.

## Rubric and 60–90s closing

Strong answers isolate execution, tier approvals by risk, verify with tests the agent cannot weaken, and budget steps/cost explicitly. Close: "Typed tools, disposable sandboxes with brokered credentials, risk-tiered approvals, verified memory, and test-gated PRs — the model is replaceable; the harness is the safety case."

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
