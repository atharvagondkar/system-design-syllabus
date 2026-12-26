---
title: Subagents, skills, plugins and hooks in the harness
group: 17 · Latest AI systems design
order: 361
---
# Subagents, skills, plugins and hooks in the harness

> 17.3 Agent harness, context & memory engineering · Priority P1

## Definition

Four harness extension mechanisms. **Subagents** are delegated model loops spawned by a main agent for bounded subtasks, returning distilled results. **Skills** are packaged procedural knowledge (`SKILL.md` plus optional scripts/references) loaded on demand. **Plugins** bundle extensions — tools, skills, hooks, MCP servers — into installable, versioned units. **Hooks** are deterministic code callbacks fired at harness lifecycle points (before/after a tool call, on session start, before compaction) that can inspect, modify, block, or log what is happening. Together they decide how a harness grows capability without growing its core.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| parent agent       |     | subagents / skills |     | tools + plugins    |
|                    | --> | / hooks            | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- return summary only ----+
```

## Intuition

Each mechanism answers a different extension question. Need parallelism or context isolation? Subagent. Need the agent to know how your team does a procedure? Skill. Need to distribute a capability bundle to many users? Plugin. Need a guarantee that holds regardless of model behaviour — formatting after every edit, blocking writes to protected paths, logging every tool call? Hook, because hooks are code, and code does not get persuaded. Confusing these — writing a skill that says "always run the formatter" instead of a hook that runs it — is the classic harness design error.

## How it works

**Subagents:** the main agent issues a brief; the harness spawns a fresh loop with its own context, possibly a cheaper model and restricted tools; only the result returns. Benefits: context firewall (raw exploration stays out of the main window), parallelism, least-privilege tools. Costs: brief-writing overhead, result distillation loss, multiplied tokens. Subagents suit read-heavy, well-bounded work; tightly coupled work suffers fragmentation.

**Skills:** three-level progressive disclosure — name/description always visible (routing), body loaded on match, bundled scripts/references used as needed. Skills are knowledge, not enforcement: the model may still deviate, so pair critical steps with hooks or verification.

**Plugins:** packaging and distribution — manifest declaring tools/skills/hooks/MCP servers, versioning, installation, enable/disable. The security surface is the point: a plugin can bring executable code and network tools, so installation is a trust decision needing review, pinning, and sandboxing.

**Hooks:** lifecycle interception points with deterministic semantics. Typical points: session start (inject context), pre-tool-call (validate/block/modify arguments), post-tool-call (format, lint, log), pre-compaction (preserve critical state), stop (verify completion criteria before allowing termination). Hooks receive structured event data and return decisions — allow, block with reason, or modified input.

```
subagent: brief -> isolated loop -> distilled result        (parallelism, context firewall)
skill:    index -> load body on match -> scripts on demand  (knowledge, progressive disclosure)
plugin:   manifest bundles tools+skills+hooks+MCP, versioned (distribution, trust boundary)
hook:     lifecycle event -> code decision: allow/block/modify/log (guarantees)
```

Composition example: a code-review plugin ships a skill (review procedure), a subagent definition (read-only reviewer), and a post-edit hook (run formatter). Each piece does the job its mechanism is good at.

## Worked example

Hypothetical: a team wants its coding agent to follow house rules: run formatter after edits, never modify `generated/` files, run unit tests before declaring done, and know the deploy procedure. As prompt instructions, compliance is maybe 85% and decays in long sessions. Rebuilt with mechanisms: a post-tool hook runs the formatter deterministically (100%); a pre-tool hook blocks writes under `generated/` with an explanatory error (100%); a stop hook runs tests and blocks termination on failure; the deploy procedure becomes a skill loaded only when deploying; code review is delegated to a read-only subagent so its exploration does not pollute the main context. The prompt shrinks, guarantees become structural, and each rule lives in the mechanism that can actually enforce it. Hypothetical compliance figures, realistic architecture.

## Comparisons & trade-offs

| Mechanism | Nature | Enforces? | Cost profile | Best for |
|---|---|---|---|---|
| Subagent | Delegated loop | No — judgement | Multiplied tokens | Parallel, context-heavy subtasks |
| Skill | Packaged knowledge | No — guidance | Loaded on demand | Procedures, domain know-how |
| Plugin | Distribution bundle | Indirectly | Install/trust overhead | Sharing capability across users |
| Hook | Deterministic code | Yes | Milliseconds of compute | Guarantees, logging, formatting |
| Prompt instruction | Advisory text | No | Always in context | Preferences, style, soft guidance |

## Failure modes & traps

- **Skill as enforcement:** "always run tests" in a skill is a suggestion; a stop hook is a guarantee. Match mechanism to required certainty.
- **Hook overreach:** blocking hooks with poor error messages trap the agent in retry loops; return actionable reasons.
- **Subagent for coupled work:** delegating interdependent edits fragments context and creates conflicts.
- **Unreviewed plugins:** installable code plus tools plus network equals supply-chain risk; pin, review, sandbox.
- **Skill index bloat:** hundreds of vague descriptions degrade routing; descriptions are routing keys, write them precisely.
- **Hook latency:** slow hooks on every tool call tax every run; keep them fast, cache, and time-box.

## Interview follow-ups

**Q: Skill or hook for "always format after editing"?** A: Hook — it must happen every time regardless of model attention. Skills carry knowledge; hooks carry guarantees.

**Q: When is a subagent worth its cost?** A: Bounded, read-heavy, parallelisable subtasks where context isolation or least-privilege tools matter more than token multiplication.

**Q: What makes plugins a security boundary?** A: They bundle executable code, tools, and network access; installing one is trusting its author, so review, pin versions, and sandbox.

**Q: Where do hooks sit in the loop?** A: At lifecycle points — session start, pre/post tool call, pre-compaction, stop — receiving structured events and returning allow/block/modify.

**Q: How do these compose?** A: A plugin ships skills for knowledge, subagent definitions for delegation, and hooks for guarantees; each mechanism does its own job.

## Cheat sheet

- Subagent = delegated loop; skill = loaded knowledge; plugin = bundle; hook = deterministic guarantee.
- Certainty required decides mechanism: must-happen → hook, know-how → skill.
- Progressive disclosure keeps skill/tool indexes cheap.
- Plugins are supply-chain trust decisions: pin, review, sandbox.
- Hooks return actionable block reasons; keep them fast.
- Subagents for bounded read-heavy work, not coupled editing.
