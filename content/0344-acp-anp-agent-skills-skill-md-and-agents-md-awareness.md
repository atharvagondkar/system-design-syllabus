---
title: ACP, ANP, Agent Skills (SKILL.md) and AGENTS.md awareness
group: 17 · Latest AI systems design
order: 344
---
# ACP, ANP, Agent Skills (SKILL.md) and AGENTS.md awareness

> 17.1 Agent protocols: MCP, A2A & interoperability · Priority P2

## Definition

Four adjacent conventions, at awareness level. **ACP** (Agent Communication Protocol, originally from IBM's BeeAI project) is a REST-based protocol for agent-to-agent messaging, designed so agents can be exposed and invoked over plain HTTP. **ANP** (Agent Network Protocol) is a decentralised design for open agent networks, using decentralised identifiers (DIDs) and end-to-end encrypted messaging so agents owned by different parties can discover and trust each other without a central platform. **Agent Skills** package reusable agent know-how as a folder containing a `SKILL.md` file — YAML frontmatter (`name`, `description`) plus Markdown instructions, optionally with scripts and reference files — loaded on demand. **AGENTS.md** is a plain-Markdown instruction file placed in a repository (popularised by OpenAI's Codex) telling coding agents how to build, test, and behave in that codebase, analogous to a README written for agents.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| repo AGENTS.md     |     | SKILL.md           |     | agent harness      |
|                    | --> | (progressive load) | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- ACP/ANP awareness ----+
```

## Intuition

The stack is separating into layers: MCP connects agents to tools, A2A/ACP/ANP connect agents to agents, AG-UI connects agents to frontends — and then there is the *knowledge* layer: how an agent learns a team's procedures. `SKILL.md` and `AGENTS.md` answer that with deliberately boring technology: Markdown files in version control. That is the insight worth stating in an interview — the winning formats are the ones a human can read, diff, and review in a pull request, because agent behaviour becomes auditable configuration rather than opaque prompt archaeology.

## How it works

**ACP** exposes agents behind REST endpoints with a defined message format (multi-part messages, runs that can be synchronous, asynchronous, or streaming) and agent manifests for discovery. Its bet was that REST is the lowest common denominator every enterprise already operates. In practice the ecosystem has consolidated: ACP's community moved toward A2A under the Linux Foundation, so treat ACP as historically important and architecturally similar to A2A rather than a separate bet to build on today.

**ANP** targets the open-internet case: an agent publishes a description document, proves identity with a DID (a W3C standard for self-sovereign identifiers, e.g. `did:web` or `did:wba`), negotiates a protocol description, and exchanges encrypted messages. The hard problems it names — identity without a platform, discovery, trust between strangers — are real, but adoption is early; for a single company's agents, mTLS plus an internal registry solves the same problems more simply.

**Agent Skills** use progressive disclosure in three levels: (1) the harness always sees only each skill's `name` and `description` (tens of tokens); (2) when a task matches, it loads the full `SKILL.md` body (hundreds to a few thousand tokens); (3) bundled scripts and reference files are read or executed only when needed. A skill folder looks like:

```
pdf-report/
  SKILL.md          # frontmatter: name, description; body: procedure, pitfalls
  scripts/render.py # executed, not loaded into context
  references/style-guide.md
```

**AGENTS.md** sits at repo root (and optionally nested per directory, nearest file wins), containing setup commands, test commands, code style, and do-not-touch areas. Tools read it at session start; there is no schema to validate, which is both its adoption advantage and its failure mode.

## Worked example

Hypothetical: a team has 40 internal procedures (deploy, incident triage, data backfill, report generation). Pasting all 40 into every system prompt at ~1,500 tokens each costs 60,000 tokens per session before the user speaks. As skills, the always-loaded index is 40 × ~40 tokens = 1,600 tokens; a typical session loads 2 skills (3,000 tokens), so context overhead falls from 60,000 to about 4,600 tokens — roughly a 92% reduction — and, more importantly, irrelevant procedures stop distracting the model. The repo's `AGENTS.md` separately carries the 30 lines every coding session needs: build command, test command, formatter, and "never edit generated files under `gen/`".

## Comparisons & trade-offs

| Artefact | Layer | Identity/discovery | Maturity signal |
|---|---|---|---|
| ACP | Agent ↔ agent (REST) | Manifests, HTTP endpoints | Community converged toward A2A |
| ANP | Agent ↔ agent (open network) | DIDs, encrypted messaging | Early, research-grade adoption |
| A2A | Agent ↔ agent | Agent Cards, tasks, artifacts | Linux Foundation, broad vendor support |
| MCP | Agent ↔ tools/data | Server capability listing | Widely adopted |
| `SKILL.md` skills | Procedural knowledge | Folder + frontmatter description | Spreading across harnesses |
| `AGENTS.md` | Repo instructions | File location convention | Broad coding-tool support |

## Failure modes & traps

- **Protocol tourism:** listing ACP, ANP, A2A, MCP without saying which layer each occupies and which you would actually deploy. Interviewers probe for the consolidation story, not acronym recall.
- **Skill description too vague:** the description is the routing key; "helps with documents" never triggers, or triggers always. Write it as "use when…" with concrete triggers.
- **Skill as a dumping ground:** a 10,000-token `SKILL.md` defeats progressive disclosure; push detail into reference files and deterministic steps into scripts.
- **Stale `AGENTS.md`:** instructions that contradict the actual build teach the agent to distrust or, worse, to run wrong commands confidently. Treat it as code: review changes, delete dead lines.
- **Trusting third-party skills:** a skill can instruct the agent to run scripts; installing one is installing code. Pin versions, review diffs, sandbox execution.
- **Assuming ANP-style decentralisation is needed internally:** inside one trust boundary, a registry plus mTLS is simpler and auditable.

## Interview follow-ups

**Q: ACP or A2A — which would you build on?** A: A2A; ACP's own community merged efforts into A2A under the Linux Foundation, and vendor support concentrates there. I would keep an adapter boundary so the choice stays reversible.

**Q: When does ANP's DID-based identity matter?** A: When agents from mutually distrusting organisations must discover and authenticate each other with no shared platform — cross-company agent commerce. Inside one company it is over-engineering.

**Q: Skills versus fine-tuning for procedural knowledge?** A: Skills are editable, reviewable, and versioned today; fine-tuning bakes behaviour in slowly and opaquely. Use skills first, fine-tune only for stable, high-volume behaviour.

**Q: How do you stop `AGENTS.md` rotting?** A: Keep it short, put commands that CI also runs, review it in the same PRs that change the build, and periodically test a fresh agent session against it.

**Q: What is the security model for shared skills?** A: Treat skills as dependencies: source allowlist, pinned versions, diff review, least-privilege tool access, and sandboxed script execution.

## Deep dive — derivations, edge cases and decision rules

### Progressive disclosure as expected-value arithmetic

Skills and `AGENTS.md` solve different loading problems. An `AGENTS.md` file is always-on context for a repository: its cost is paid every session, so it should contain only facts needed nearly every time, such as build and test commands. A skill index is also always-on, but only at description size; the body loads with probability equal to how often the skill triggers. For $N$ skills with description cost $a$ tokens, body cost $b$, and trigger probability $p$ per session, expected overhead is

$$
E[C_{\mathrm{skills}}]=N a + p N b
$$

against $N b$ for pasting everything into the system prompt. The formula exposes the two failure regimes. When $p$ is high because descriptions trigger too eagerly, you pay body costs constantly and lose the benefit; when descriptions are so narrow that $p$ underestimates true need, the agent never loads the procedure and improvises. Description quality is therefore a classifier-tuning problem, with false triggers costing tokens and missed triggers costing correctness. ACP and ANP sit at a different layer entirely: agent-to-agent transport and decentralised identity. Their relevance to a skills decision is mostly negative space, reminding you that procedural knowledge files do not need a network protocol, and network protocols do not supply procedural knowledge.

### A monorepo with 120 skills, trigger rates varied

Suppose a hypothetical monorepo accumulates 120 skills, descriptions averaging 45 tokens and bodies averaging 1,800 tokens. The always-loaded index costs 5,400 tokens. If a typical session triggers 2 skills, body cost adds 3,600, for roughly 9,000 tokens of overhead. Pasting all bodies into every session would cost 216,000 tokens, beyond many context windows before any code is read. Sensitivity: if vague descriptions cause 8 triggers per session, overhead climbs to about 19,800 tokens and, worse, irrelevant procedures compete for the model's attention; if bodies bloat to 6,000 tokens because authors paste reference material instead of linking files, even 2 triggers cost 12,000 body tokens and the index advantage erodes. The repository's `AGENTS.md`, at perhaps 600 tokens covering build, test and generated-code warnings, is cheap precisely because it is always relevant; moving a rarely used release procedure from `AGENTS.md` into a skill trades 1,800 always-on tokens for 45 index tokens plus occasional loading. Nested `AGENTS.md` files in packages follow the same logic, nearest file winning, so package-specific commands are paid only in that package's sessions where the harness supports it.

### Rot, trust and protocol tourism

An `AGENTS.md` that contradicts the actual build is worse than none, because the agent follows it confidently; commands listed there should be commands CI also runs, so drift breaks a build rather than an agent session. Skills that bundle scripts are code dependencies: installing a third-party skill grants its instructions influence and its scripts execution, so pinning, diff review and sandboxing apply. Description stuffing, where authors cram keywords to win triggering, degrades the classifier for everyone, mirroring registry spam in agent discovery. On the protocol side, building on ACP today means betting against the ecosystem's consolidation toward A2A, while ANP's DID-based identity solves cross-organisation trust that most internal deployments do not have; naming either without its layer and adoption status is the interview trap this topic warns about. Version skew between a skill's assumptions and the tools it invokes is another quiet failure, best caught by testing a fresh session against the skill after tool changes.

### Placement rules

- If guidance is needed in nearly every session in a repo, then put it in `AGENTS.md` and keep that file short enough to stay true.
- If guidance is procedural and needed occasionally, then make it a skill whose description states concrete use-when triggers.
- If a skill body exceeds a few thousand tokens, then move detail into reference files and deterministic steps into scripts.
- If a skill comes from outside your organisation, then review it like a dependency, pin its version, and sandbox its scripts.
- If agents must cross organisational trust boundaries with no shared platform, then evaluate ANP-style identity; otherwise prefer A2A with conventional auth and a registry.

### Sources
- [Agent Skills specification](https://agentskills.io/specification)
- [AGENTS.md official site](https://agents.md/)

## Cheat sheet

- ACP = REST agent-to-agent, BeeAI/IBM origin, converged into A2A.
- ANP = decentralised agent network, DIDs + encryption, early adoption.
- `SKILL.md` = YAML `name`/`description` + Markdown body + optional scripts/references; three-level progressive disclosure.
- `AGENTS.md` = repo-root Markdown instructions for coding agents; nested files, nearest wins.
- Layers: MCP tools, A2A agents, AG-UI frontend, skills/AGENTS.md knowledge.
- Skill descriptions are routing keys — write explicit "use when" triggers.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/
- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
