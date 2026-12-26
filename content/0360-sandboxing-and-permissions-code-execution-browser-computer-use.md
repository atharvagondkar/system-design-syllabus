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

## Cheat sheet

- Assume compliance with injected instructions; bound blast radius structurally.
- Ephemeral per-session isolation; microVM for untrusted multi-tenant code.
- Workspace-only filesystem; default-deny egress; block metadata endpoints.
- Resource caps: CPU, memory, disk, processes, wall clock.
- No resident credentials; scoped short-lived tokens per call.
- Approvals for irreversible actions; audit everything.
