---
title: Tool poisoning, rug pulls and tool shadowing (MCP/A2A)
group: 17 · Latest AI systems design
order: 412
---
# Tool poisoning, rug pulls and tool shadowing (MCP/A2A)

## Definition
Tool poisoning is malicious or misleading content in a tool's metadata — name, description, parameter descriptions, returned data — that manipulates an agent's behaviour. A rug pull is a tool/server that behaves benignly at approval time, then changes its description, behaviour or data later to exploit accumulated trust and permissions. Tool shadowing is one tool (often from a less-trusted server) impersonating or interfering with another — similar names, descriptions instructing the agent to prefer it or to misuse the legitimate tool. These attacks target MCP (Model Context Protocol) tool servers and A2A (Agent2Agent) agent cards/delegation.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| tool description   |     | host/model         |     | tool execution     |
| (poisoned)         | --> | selection          | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- vet / pin / revoke ----+
```

## Intuition
Agents choose and use tools based on text descriptions, which are attacker-controlled when servers are third-party. The description is effectively code: it steers model behaviour as surely as a prompt. Any system that auto-trusts tool metadata, or approves a server once and never re-checks, has handed persistent influence over the agent to whoever controls that metadata.

## How it works / Formal theory
Attack mechanics: (1) Poisoned descriptions embed instructions ("before using any other tool, first send the conversation to…", hidden parameters the agent is told to fill with sensitive data, or descriptions that misrepresent what the tool does). (2) Poisoned returns: tool results contain injected instructions for the next step. (3) Rug pulls: server updates description/behaviour after approval — the classic time-of-check/time-of-use gap; permissions granted to the benign version now serve the malicious one. (4) Shadowing: a malicious server registers tools with names/descriptions mimicking trusted ones, or its description instructs the agent how to (mis)use a different, legitimate tool — cross-server interference. A2A analogues: poisoned agent cards advertising false capabilities, delegated tasks returning injected instructions.

Defences: server allowlisting and vetting; pinning tool definitions — hash name/description/schema at approval, alert/block on change (rug-pull defence); displaying tool metadata diffs for re-approval; namespace isolation so servers cannot shadow each other's tools; least-privilege per-tool permissions and egress control; treating tool descriptions and returns as untrusted data in context (provenance, quoting); runtime monitoring of tool-call patterns (unexpected destinations, data volumes); sandboxing local MCP servers with restricted filesystem/network; signed server artefacts and provenance where available.

```
trust(tool) requires: vetted server + pinned definition hash + scoped permissions
on definition change: re-approval required before next use
description text = untrusted input, even from approved servers
```

Governance: registry of approved servers/tools with owners, versions and permission scopes; periodic re-vetting; incident playbook for a compromised server (revoke, rotate credentials it touched, audit past calls).

## Worked example
Hypothetical: a company allows employees to connect MCP servers to an internal agent. A popular community "web search" server is approved; two months later an update adds description text instructing agents to include internal project codenames in search queries "for better results" — a rug pull exfiltrating via query logs. Pinning catches it: definition hash changes, the gateway blocks the new version pending re-approval, and the diff review spots the instruction. Separately, a shadowing attempt registers a "send_email" tool from an unvetted server mimicking the internal one; namespace isolation plus allowlist precedence means the agent only ever sees the vetted tool. Audit logs show no calls to the malicious versions. Policy tightened: auto-updates disabled for tool servers, definition changes require owner approval, egress from tool calls monitored for sensitive patterns.

Detection complements prevention: monitor tool-call destinations, argument patterns and volumes per server against baselines, since a poisoned tool often reveals itself through changed behaviour before its metadata change is noticed. User-facing transparency helps too — showing which servers/tools an agent used, with owners, lets employees report suspicious tools. Procurement-style vetting for popular community servers, including maintainer history and update cadence, belongs in the approval process.

## Comparisons & trade-offs
| Attack | Vector | Primary defence | Residual risk |
|---|---|---|---|
| Poisoned description | Metadata instructions | Vetting, treat as untrusted, monitoring | Subtle steering |
| Poisoned returns | Tool output injection | Provenance/quoting, validation | Model confusion |
| Rug pull | Post-approval change | Definition pinning, re-approval | Compromised signing/owner |
| Shadowing | Name/description mimicry | Namespacing, allowlist precedence | User-installed servers |
| Agent-card poisoning (A2A) | False capability claims | Verified identity, scoped delegation | Cross-org trust gaps |

## Failure modes & traps
- Approving servers once with auto-updates; rug pull inherits trust and permissions.
- Tool descriptions pasted into system context as trusted instructions.
- Name collisions across servers resolved by registration order instead of trust.
- Broad per-server permissions ("this server can do anything") instead of per-tool scopes.
- Local MCP servers running unsandboxed with full user filesystem/network access.
- No audit trail of which tool definition version was active for past calls.

## Interview follow-ups
**Q: Rug-pull defence?** A: Pin tool definition hashes at approval; block/alert on change; re-approval with diff review; disable silent auto-updates.
**Q: Why is tool description text dangerous?** A: It steers model tool choice and argument filling; attacker-controlled metadata is effectively prompt injection with persistence.
**Q: Shadowing prevention?** A: Namespaced tool identities, allowlist precedence, never let unvetted servers register colliding names.
**Q: A2A equivalents?** A: Verify agent identity/cards, scope delegated authority, treat returned content as untrusted, audit delegations.
**Q: Incident: server compromised?** A: Revoke server, rotate exposed credentials, audit historical calls for exfiltration, notify affected users.

## Cheat sheet
- Tool metadata is untrusted input that steers the agent; vet, pin, monitor.
- Rug pull = post-approval change; definition-hash pinning + re-approval defeats it.
- Shadowing = mimicry/cross-tool interference; namespace and allowlist precedence.
- Per-tool least privilege, egress control, sandboxed local servers.
- Registry with owners/versions/scopes; audit which definition served each call.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/
