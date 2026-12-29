---
title: 'Design MCP Apps and UI resource serving at scale: sandboxing, CSP, versioning and CDN caching'
group: 17 · Latest AI systems design
order: 519
---
# Design MCP Apps and UI resource serving at scale: sandboxing, CSP, versioning and CDN caching

> 17.1 Agent protocols: MCP, A2A & interoperability

## Definition

MCP Apps (SEP-1865) is the stable first official extension: servers declare UI templates as ui:// resources ahead of time, and supporting hosts render the shipped HTML in a sandboxed iframe inside the conversation. Serving those UIs at scale is a supply-chain and isolation design as much as a CDN design: immutable content-addressed bundles, version pinning per tool declaration, staged rollout with instant rollback, cache keys that never contain user data, content security policy locked to declared origins, minimal sandbox attributes, and a host bridge treated as an untrusted API whose every message is validated and whose every requested tool call is authorised as the user. Hosts without Apps support receive a designed text fallback, and server state remains truth while UI state is a rehydratable view.

> Evidence note: built from public LinkedIn posts paraphrased 2026-12-29 and primary MCP/Claude sources; author claims are labelled unverified, roadmap items are not firm commitments, and beta/stable/GA status is stated per primitive. Worked examples use hypothetical numbers, labelled as such, unless a source is named.

## Intuition

An MCP App is code from a server running inside a host's trust boundary, one click away from user-authorised actions. That sentence should drive the architecture. The bundle pipeline needs the discipline of shipping software — signing, review, scanning, staged rollout, kill switch — because a compromised or careless server otherwise ships arbitrary UI into every supporting host at once. The bridge needs the discipline of a public API, because the frame will ask for things. And the caching layer needs the discipline of never mixing user data into shared cache keys, because CDN efficiency is not worth a cross-user leak. Get those three disciplines right and Apps become a genuine multi-surface asset; skip them and the first incident ends the programme.

## How it works / Formal framework

- **Immutable bundles, pinned versions.** Content-addressed UI bundles; tool declarations pin exact versions; staged rollout by host and tenant cohort; rollback and per-version kill switch degrade to text.
- **CDN caching without user data.** Bundles cached by hash at the edge; personalised data fetched through authorised APIs, never baked into cacheable artefacts; cache keys audited for identity leakage.
- **Sandbox and CSP contract.** Minimal sandbox attributes, CSP allowlist from declared origins only, no host credentials in frame, no ambient conversation access; policy enforced by host, declared by server, verified in review.
- **Bridge as defended API.** Schema-validated messages, UI-initiated tool calls authorised under the same policy as model-initiated calls, rate limits, attribution distinguishing UI-initiated actions in audit.
- **State sync and fallback.** Server truth, UI view; rehydration on reconnect, versioned state schema, conflict rules with concurrent agent action, structured text fallback for unsupported hosts.

The quantitative spine is:

$$\text{edge hit rate}=\frac{\text{bundle fetches served from CDN}}{\text{all bundle fetches}}\qquad \text{blast radius}=\text{hosts}\times\text{tenants on a bundle version}$$

Bundle immutability makes high edge hit rates safe; blast radius arithmetic is why rollout is staged — a bad version's reach is a product of hosts and tenants, and the kill switch must shrink it in minutes.

## Diagram

```text
Bundle built, signed, scanned, content-addressed
        |
        v
CDN serves immutable bundle by hash
        |
        v
Host renders in sandboxed iframe with CSP
        |
        v
Bridge validates messages, authorises tool calls
        |
        v
Server state truth, UI rehydrates, text fallback ready
```

## Worked example

Hypothetical worked example (illustrative numbers only). A platform hosts 300 MCP Apps across 12 hosts, serving 2M renders a day. Immutable bundles average 180KB; CDN edge hit rate reaches 97%, so origin bundle traffic is trivial and time-to-interactive is dominated by authorised data calls, not UI fetch. A new bundle version rolls out to 1% of tenants, then 10%, gated on render success and bridge error rate by host. Version 14 of a popular analytics App ships a bridge bug: error rate spikes in the 1% cohort, the kill switch degrades that version to text within minutes, and no tenant beyond the cohort sees it. Security review catches a different class: an App requesting a CSP origin not in its declaration is rejected at publish time, before any host renders it. Unsupported hosts, 22% of sessions, complete tasks through structured text fallback at lower but acceptable rates, measured rather than assumed.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Server-rendered HTML per request | Always current, personalisation easy | No CDN efficiency, user data in render path, harder review | Internal tools with tiny scale |
| Immutable bundles plus authorised data APIs | CDN scale, reviewable artefacts, staged rollout | Bundle pipeline and version discipline required | Production Apps default |
| Host-native UI components only | Maximum host control and consistency | No server innovation, per-host implementation cost | Regulated surfaces where hosts dictate UX |
| Link out to web app | Full browser capability | Context and attribution break, completion drops | Long complex workflows beyond chat |

Publish-time gates are the cheapest security: signature, CSP declaration match, bundle scanning and version pinning checked before any host can render, not after an incident.

## Failure modes & traps

- Mutable bundle URLs, so review approves one artefact and users run another.
- User data baked into cacheable bundles or cache keys, leaking across tenants at the edge.
- Bridge tool calls authorised more loosely than model-initiated calls because a human clicked.
- CSP declared broadly for convenience, quietly granting the frame arbitrary origins.
- No kill switch or text fallback, making a bad bundle a host-wide outage.

## Interview follow-ups

**1. How are bundles reviewed at catalogue scale?**
Automated scanning and policy checks for all, human review tiered by requested permissions and reach; provenance and signing required for listing.

**2. State conflict: user edits in App while agent acts in chat?**
Versioned state with optimistic concurrency; side-effecting actions revalidate current state, conflicts surface to the user rather than overwriting.

**3. Accessibility across hosts?**
Text equivalents and keyboard paths are publish requirements; fallback text doubles as the accessibility baseline and is tested as such.

**4. Cache invalidation for a compromised bundle?**
Content addressing means a new hash, plus kill switch at host policy level so even cached copies stop rendering.

**5. Metrics that gate rollout stages?**
Render success by host, bridge errors and authorisation denials, fallback rate, time-to-interactive, completion versus text.

## Mastery check

- Design the bundle pipeline: build, sign, scan, pin, stage, kill.
- Specify sandbox, CSP and bridge authorisation contracts.
- Prove CDN caching cannot leak user data across tenants.
- Map bundle and bridge serving to AWS, GCP and Azure.

## Sources

- Sydney Runkle, 2026-12-28, seed post: all-in on MCP for 2027, persistent agents, Tasks/Events/Skills/Elicitation/Apps, roadmap — https://lnkd.in/p/dFbmWssC (author claims labelled; 6B downloads unverified)
- Suresh Manikandan Natarajan, 2026-06-30, MCP Apps explainer: ui:// template, sandboxed iframe, prefetch/security review, SEP-1865 — https://www.linkedin.com/posts/sureshnsm_mcp-genai-aiagents-activity-7477623957890842624-AwkN (author claims unverified)
- MCP project, roadmap (updated 2026-11-16; current thinking, not firm commitments; next spec targeted 2027-03-30) — https://modelcontextprotocol.io/development/roadmap (primary source)
- Darko Herceg, 2026-07-19, future of MCP 2027: stateless, Tasks, Enterprise-Managed Authorization, Apps, Server Cards — https://www.linkedin.com/posts/darko-herceg-073a322b9_the-future-of-mcp-whats-coming-in-2027-activity-7484607997344710656-ysAb (pre-spec-final; Server Cards still beta/working-group)
- Re-verify fast-changing spec, extension-status and host-support claims against primary documentation before building or teaching; treat reported numbers as author claims until replicated.
