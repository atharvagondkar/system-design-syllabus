---
title: Agent identity and delegated authority: whose permissions, how scoped
group: 17 · Latest AI systems design
order: 413
---
# Agent identity and delegated authority: whose permissions, how scoped

## Definition
Agent identity is the distinct, verifiable identity an agent acts under — its own credentials, not a shared API key or the developer's account. Delegated authority is the mechanism by which a user or system grants that agent bounded permission to act on their behalf: scoped, time-limited, revocable, and attenuated as it passes through subagents and tools. The design questions are whose permissions apply to each action, how narrow they are, and how accountability traces back.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| human identity     |     | delegated agent    |     | scoped tool access |
|                    | --> | authority          | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- audit who authorised ----+
```

## Intuition
An agent with the user's full credentials is a confused deputy waiting for an injection; an agent with no identity cannot be audited, rate-limited or revoked. The mature pattern mirrors human delegation: the agent has its own identity, receives a scoped grant for a task ("read these folders, draft but do not send, expires in 1 hour"), and every action is attributable to agent + grant + delegating user.

## How it works / Formal theory
Identity layer: workload identity for the agent service (mTLS/SPIFFE-style, cloud IAM roles), per-agent-instance identity for multi-agent systems, and user identity from the session. Authorisation combines them: action allowed only if agent policy AND user grant AND resource policy permit — intersection, not union.

Delegation mechanics: OAuth-style token exchange / on-behalf-of flows where the agent exchanges user consent for a downscoped access token (audience-bound to the tool/API, scopes limited to task needs, short expiry). Capability-style tokens (macaroon/Biscuit-like) support attenuation: a subagent receives a strictly narrower grant than its parent, never broader. Standing grants for recurring tasks need explicit user approval, visible scope, and easy revocation.

Scoping dimensions: resources (which repos/folders/accounts), actions (read/draft/send/delete), limits (spend caps, rate, recipient allowlists), time window, and context (only within this task/session). Confirmation gates complement scoping for irreversible actions within scope.

Multi-agent and cross-org (A2A): delegation chains must be verifiable — each hop attenuates, identity of each agent is authenticated (signed agent cards, mTLS), and the final tool server can evaluate the full chain: original user, delegating agents, scopes at each hop. Confused-deputy defence: tool servers authorise based on the grant presented, not on the agent's ambient authority.

Lifecycle: provisioning, rotation, revocation (immediate effect on tool gateways), break-glass, and audit joining agent identity + grant id + user id on every action.

```
effective_permission = agent_policy ∩ user_grant ∩ resource_policy
subagent_grant ⊆ parent_grant        # attenuation only, never amplification
token = audience-bound + scope-limited + short-lived + revocable
```

## Worked example
Hypothetical: a finance-ops agent prepares payment runs. Identity: the agent service has its own workload identity; each run gets a task grant from the requesting manager via token exchange — scope: read invoices in one entity, create draft payment batch up to a value cap, no release permission, 2-hour expiry. A subagent verifying bank details receives an attenuated grant: read-only on vendor master for named vendors. The payment API checks grant scope and cap deterministically; releasing the batch requires a human approver with separate authority. When an injection attempt in an invoice PDF tries to add a new payee, the tool call fails authorisation — the grant has no vendor-create scope — regardless of model compliance. Audit shows user, agent, grant and subagent chain for every call; revoking the grant mid-run stops further actions within seconds at the gateway.

Consent UX is part of the security design: grant requests must state scope, duration and data access in plain language, with defaults at the narrowest useful scope and one-tap revocation in a visible grants dashboard. Dark patterns here — pre-ticked broad scopes, buried revocation — recreate the over-privilege problem with user signature attached. Measure grant scope distribution; if most grants are maximal, the UX or the scoping options are failing.

## Comparisons & trade-offs
| Model | Accountability | Blast radius | Friction | Verdict |
|---|---|---|---|---|
| Shared API key | None | Whole system | None | Unacceptable beyond prototypes |
| Agent uses user's full token | User only | User's full access | Low | Confused deputy risk |
| Agent identity + scoped grant | Agent + user + grant | Task-bounded | Consent UX | Target design |
| Standing broad grant | Agent + user | Broad, persistent | Low | Only with strong monitoring |
| Per-action approval | Highest | Minimal | High | Irreversible actions |

## Failure modes & traps
- Agents running under developer/service accounts with production-wide permissions.
- Grants that never expire and cannot be revoked quickly.
- Subagents inheriting parent's full authority instead of attenuated scopes.
- Tool servers trusting agent identity alone, ignoring the user grant (confused deputy).
- Scope defined by tool name only, not resources/limits ("can use email" vs "can draft to team").
- Audit logs missing grant id, making accountability reconstruction impossible.

## Interview follow-ups
**Q: Whose permissions should an agent use?** A: Intersection of agent policy, user's scoped grant and resource policy — never the user's full credentials, never ambient service authority.
**Q: Subagent delegation rules?** A: Attenuation only; each hop narrows scope/time/limits; chain is verifiable by tool servers.
**Q: Token design?** A: Audience-bound, scope-limited, short-lived, revocable; token-exchange/on-behalf-of flows from user consent.
**Q: Standing vs per-task grants?** A: Per-task by default; standing grants explicit, visible, revocable, monitored.
**Q: Revocation speed?** A: Gateway-enforced checks so revocation takes effect immediately, not at token expiry.

## Cheat sheet
- Agent has own identity; acts under scoped, expiring, revocable user grants.
- Effective permission = agent ∩ grant ∩ resource policy.
- Attenuation through subagents/A2A hops; verifiable delegation chains.
- Scope by resource, action, limits, time — not just tool name.
- Audit joins user + agent + grant on every action.
