---
title: Sandboxing and permissions: code execution, browser/computer use
group: 17 · Latest AI systems design
order: 360
---
# Sandboxing and permissions: code execution, browser/computer use

> 17.3 Agent harness, context & memory engineering · Priority P0

## Definition

**Sandboxing** confines agent-executed code, browsing, and computer use to an isolated environment where mistakes or malice cannot harm production systems, other tenants, or the host: restricted filesystem, network egress controls, resource limits, and disposable state. **Permissions** are the complementary policy layer deciding what the agent may attempt at all — which tools, which data, which actions need human approval. Sandboxing assumes the agent *will* eventually run something harmful, whether through error, prompt injection, or a compromised tool, and bounds the blast radius.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| agent code/browser |     | sandbox +          |     | filesystem/network |
|                    | --> | permissions        | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- audit + kill switch ----+
```

## Intuition

Giving an agent code execution without a sandbox is giving an intern root on production because they seemed trustworthy. The model is persuadable by design — it follows instructions in context, including instructions planted in web pages, documents, and tool outputs. So the security model cannot be "the model will refuse"; it must be "even if the model complies with the attacker's instruction, the environment cannot reach anything valuable". Permissions reduce what can be attempted; sandboxing bounds what an attempt can achieve. You need both.

## How it works

**Isolation levels**, weakest to strongest: process-level restrictions (same host, limited user, seccomp/AppArmor); containers (namespaces, cgroups, read-only root filesystem); microVMs (Firecracker-style, separate kernel per session); full VMs or dedicated hosts for the most sensitive work. Ephemeral per-session environments, destroyed afterwards, prevent persistence of compromise and cross-session contamination.

**Filesystem:** workspace-only writable area, no access to host credentials, config, or other tenants' data; secrets injected just-in-time for specific tools, never sitting in the environment. **Network:** default-deny egress with an allowlist of domains/APIs the task needs; block cloud metadata endpoints (169.254.169.254) — a classic credential-theft path; proxy and log egress. **Resources:** CPU, memory, disk, process count, and wall-clock caps; fork bombs and crypto-mining should be boring non-events. **Browser/computer use:** isolated browser profile with no logged-in personal sessions, download controls, and the same egress policy; screenshots and page content treated as untrusted input, because they are the injection vector.

```
defence in depth:
  permissions (tool allowlist, approval gates)
  -> sandbox (fs, network, resources, ephemeral)
  -> egress proxy (allowlist, logging)
  -> audit (every command, file change, network call recorded)
blast radius = what sandbox can reach x what credentials it holds (keep both minimal)
```

**Approval gates** sit above the sandbox for actions that are legitimate but irreversible: sending external email, payments, production deploys, deleting data. The sandbox makes exploration safe; approvals govern commitment. Audit logging of commands, diffs, and network calls makes incidents reviewable and behaviour evaluable.

## Worked example

Hypothetical: a data-analysis agent executes Python over uploaded CSVs for 500 users/day. Each session gets an ephemeral microVM: 2 vCPU, 4 GB RAM, 60-second wall clock, writable workspace only, no network except a package registry mirror, no credentials in environment. A prompt-injected spreadsheet cell instructs the agent to exfiltrate data to an external URL and read cloud metadata credentials. Both fail structurally: egress to the URL is not allowlisted, the metadata endpoint is blocked, and there are no credentials to steal. The attempt is logged, the session flagged. Cost side, hypothetically: microVM startup ~200ms and per-session compute of a few cents — cheap insurance against a breach whose cost is not measured in cents.

## Comparisons & trade-offs

| Isolation | Startup | Strength | Typical use |
|---|---|---|---|
| Process restrictions | Instant | Weak; shared kernel/host | Trusted internal scripts |
| Container | ~100ms–1s | Moderate; kernel shared | Standard code execution |
| MicroVM (Firecracker) | ~100–300ms | Strong; separate kernel | Multi-tenant untrusted code |
| Full VM / dedicated host | Seconds–minutes | Strongest | Regulated, high-value workloads |
| Browser sandbox profile | Fast | Contains web actions | Computer-use agents |
| No sandbox, permissions only | — | Relies on model compliance | Never for code execution |

## Failure modes & traps

- **Credentials in the sandbox environment:** API keys and cloud tokens readable by any executed code; inject narrowly scoped, short-lived tokens per tool call instead.
- **Egress wide open:** exfiltration and metadata-endpoint theft become trivial; default-deny with allowlists.
- **Persistent sandboxes:** compromise or planted files survive across sessions/users; ephemeral per session.
- **Approval fatigue:** gating everything trains humans to click approve; gate irreversible/high-impact actions only, batch the rest.
- **Sandbox escape via tool confusion:** a "safe" tool that shells out unsandboxed; every execution path needs the same confinement.
- **No audit trail:** after an incident you cannot reconstruct what ran; log commands, diffs, egress.

## Interview follow-ups

**Q: Why not rely on the model refusing harmful instructions?** A: Models follow context; injection makes attacker text part of context. Sandboxing bounds consequences when — not if — the model complies.

**Q: Container or microVM for multi-tenant code execution?** A: MicroVM when tenants are mutually untrusted and code is arbitrary; separate kernels remove a class of escape risk containers share.

**Q: What network policy?** A: Default-deny egress, allowlist per task, block metadata endpoints, proxy and log everything.

**Q: How do approvals and sandboxing interact?** A: Sandbox makes exploration safe; approvals gate irreversible commitments outside the sandbox — sends, payments, deploys, deletions.

**Q: How are secrets handled?** A: Never resident in the sandbox; short-lived, narrowly scoped tokens injected per authorised tool call by the runtime.

## Deep dive — derivations, edge cases and decision rules

### Expected loss, capacity packing, and approval queues

Sandbox design is expected-loss arithmetic. If an agent session has probability $p$ of attempting a harmful action (error or injection), and the sandbox limits damage to $D$ when it succeeds, expected loss per session is roughly

$$E[\text{loss}] \approx p \times P(\text{escape or reach}) \times D$$

with each control acting on a different factor. Permissions reduce $p$ for whole action classes; isolation reduces the reach term; removing resident credentials reduces $D$ by orders of magnitude, so credential hygiene dominates exotic isolation. Capacity packing: a 64 GB host with sessions capped at 4 GB fits at most 16 concurrent sessions by memory, but at 700 MB median use, caps waste capacity unless overcommit with pressure-based eviction is accepted. Startup latency amortises similarly: a 300 ms microVM boot is irrelevant in a 60-second analysis session and decisive in a 2-second snippet runner, where pre-warmed pools convert boot cost into idle capacity cost.

Approval gates form a queue. If gated actions arrive at rate $\lambda$ per hour and reviewers clear $\mu$ per hour, utilisation $\rho = \lambda/\mu$ must stay below 1, and waiting grows sharply as $\rho$ approaches 1. Gating everything is not safer if the queue teaches reviewers to approve reflexively; measured reviewer catch rate is part of the control.

### Second example: browser agent for travel research

Hypothetical: a browser agent researches flights and hotels for employees, 800 sessions a day, in isolated browser profiles with egress allowlisted to travel sites and the corporate booking tool. It may search and compare freely, but purchase requires approval, and payment credentials are injected by the booking tool only after approval, never visible to the browser. Suppose injection attempts appear in 0.3% of sessions (about 2.4 a day) via poisoned listings urging the agent to book through an external site or reveal traveller details. Egress policy blocks the external booking domain, the profile holds no personal sessions or saved cards, and traveller details are supplied per task with only the fields needed. Expected successful exfiltrations are near zero structurally, not because the model reliably refuses.

Sensitivity: widen egress to the open web "for better prices" and the same 2.4 daily attempts gain a reachable destination; even a 10% success rate means roughly 7 successful diversions a month. Tighten approvals so every search over a price threshold needs review, and if that gates 300 actions a day against reviewer capacity of 240, the queue grows unboundedly and travellers bypass the tool. Gate only the purchase step — about 90 approvals a day — and utilisation stays near 0.4 with review quality intact. Control placement determines both safety and adoption.

### Edge cases isolation must survive

- **Tool-path escape:** code execution is sandboxed, but a file-download tool writes outside the workspace; every execution and write path needs the same confinement.
- **DNS exfiltration:** egress allowlists checked by hostname can be bypassed via DNS tunnelling or redirects to attacker domains; resolve, pin, and re-check on redirect.
- **Resource exhaustion as denial of service:** a session fills disk with logs or spawns processes to the cap, starving neighbours; per-session quotas on all dimensions, enforced by the kernel.
- **Screenshot injection:** computer-use agents read pixels containing instructions; treat screen content as untrusted input with the same status as web text.
- **Snapshot contamination:** pre-warmed sandbox images containing cached credentials or prior tenant data; build images from clean bases and scrub between sessions.

### Decision rules

- If code is arbitrary and tenants are mutually untrusted, then use microVM-grade isolation; containers alone leave a shared-kernel escape class.
- If a credential is not needed inside the sandbox, then it must not exist there; inject short-lived scoped tokens per authorised call.
- If egress destinations cannot be enumerated, then proxy and log all egress and treat the session as high-risk with tighter resource and data limits.
- If approval utilisation $\rho$ exceeds about 0.7 sustained, then narrow gating to irreversible actions or add reviewers; queue pressure destroys review quality.
- If startup latency exceeds 10% of median session duration, then pre-warm pools, but only from scrubbed images with no resident secrets.

### Sources

- [Firecracker — Secure and fast microVMs](https://firecracker-microvm.github.io/)
- [gVisor documentation — Application kernel for containers](https://gvisor.dev/docs/)

## Cheat sheet

- Assume compliance with injected instructions; bound blast radius structurally.
- Ephemeral per-session isolation; microVM for untrusted multi-tenant code.
- Workspace-only filesystem; default-deny egress; block metadata endpoints.
- Resource caps: CPU, memory, disk, processes, wall clock.
- No resident credentials; scoped short-lived tokens per call.
- Approvals for irreversible actions; audit everything.
