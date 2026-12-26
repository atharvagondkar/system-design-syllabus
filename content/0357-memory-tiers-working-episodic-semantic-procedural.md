---
title: Memory tiers: working, episodic, semantic, procedural
group: 17 · Latest AI systems design
order: 357
---
# Memory tiers: working, episodic, semantic, procedural

> 17.3 Agent harness, context & memory engineering · Priority P1

## Definition

Agent **memory tiers** adapt a cognitive-science taxonomy to system design. **Working memory** is the current context window: what the model can see right now. **Episodic memory** stores records of past interactions and events — sessions, tasks, outcomes — retrievable later. **Semantic memory** stores distilled facts and knowledge about the user, domain, and world, independent of when they were learned. **Procedural memory** stores how to do things: skills, playbooks, learned routines, and tool-use patterns. The tiers differ in storage, retrieval, update rules, and failure modes; conflating them produces agents that either forget everything or remember everything uncritically.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| working memory     |     | episodic /         |     | procedural skills  |
|                    | --> | semantic store     | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- retrieve + write-back ----+
```

## Intuition

A new employee has the same structure: what is on their desk now (working), memories of past projects (episodic), knowledge of the business (semantic), and skills (procedural). Good organisations externalise each appropriately — notes, records, wikis, training. For agents, the context window is a small desk; everything else must be written down somewhere and fetched when relevant. The design questions are what to write, where, how to retrieve it, when to update or delete it, and how much to trust it.

## How it works

**Working memory:** the assembled context — instructions, conversation, tool results. Managed by budgeting and compaction; volatile by design.

**Episodic memory:** append-only records of sessions/tasks with timestamps, participants, summary, outcome, and links to artefacts. Retrieval by recency, similarity, or entity. Use: "last time we deployed this service, the migration failed at step 3." Stored in a database with embeddings for semantic search over summaries.

**Semantic memory:** fact store — user preferences, project facts, entity attributes — often key-value or a knowledge graph, updated by extraction from conversations and tools. Each fact needs provenance, timestamp, and confidence, because facts change and conflict: "prefers email summaries" (March) versus "switched to Slack" (June). Update policy — overwrite, version, or flag conflict — is the hard part.

**Procedural memory:** skills (`SKILL.md` files), prompt templates, tool-use recipes, and, at the extreme, fine-tuned behaviour. Updated deliberately through review, not automatically from every session, because a bad procedure learned once repeats forever.

```
write path: session -> extract episodes + candidate facts -> dedupe/conflict-check -> store with provenance
read path: task -> retrieve top-k episodes/facts by relevance+recency -> inject into context (labelled)
forgetting: TTLs, supersession, user deletion requests, confidence decay
```

Retrieval quality gates everything: injecting irrelevant memories is worse than none, so relevance thresholds, recency weighting, and source labels ("from session on 12 May") matter. Privacy and tenancy: memory is per-user/per-tenant with strict isolation, export, and deletion; a memory leak across tenants is a security incident, not a bug.

## Worked example

Hypothetical: a personal work assistant across 200 sessions. Working memory holds today's thread. Episodic: "on 3 June you approved the vendor contract after legal review" — retrieved when the vendor resurfaces. Semantic: "manager is Priya; team standup 10:00; prefers bullet summaries" — injected into most sessions at a cost of ~200 tokens. Procedural: a skill for preparing the weekly report, loaded only on Fridays. Without tiers, the naive design stuffs all 200 session transcripts into retrieval; a query about the vendor returns five near-duplicate chunks, one containing an outdated price that the model confidently repeats. With tiers, the semantic store holds the current price with provenance and date, episodic holds the negotiation story, and the answer cites both correctly. Hypothetical, but the failure it avoids is the common one.

## Comparisons & trade-offs

| Tier | Contents | Storage | Update rule | Main risk |
|---|---|---|---|---|
| Working | Current context | Window | Per-turn assembly | Overflow, distraction |
| Episodic | Past sessions/events | DB + embeddings over summaries | Append-only | Stale episodes treated as current |
| Semantic | Facts, preferences | KV store / graph with provenance | Extract, dedupe, supersede | Wrong/conflicting facts persist |
| Procedural | Skills, playbooks | Files, templates, fine-tune | Reviewed, versioned | Bad procedure repeats forever |

## Failure modes & traps

- **Remembering everything:** unfiltered extraction fills memory with trivia and errors; retrieval then surfaces noise with false authority.
- **No provenance or dates:** the agent cannot tell a current fact from a superseded one; every memory needs source and timestamp.
- **Memory poisoning:** user or tool content plants false "facts" that persist across sessions; extraction needs trust levels by source.
- **Cross-tenant leakage:** shared memory stores without strict isolation; treat memory as sensitive user data.
- **Procedural drift:** auto-updating skills from sessions without review bakes in mistakes.
- **Retrieval without thresholds:** always injecting top-k memories even when irrelevant; below-threshold means inject nothing.

## Interview follow-ups

**Q: Episodic versus semantic memory?** A: Episodic is dated records of events; semantic is distilled, timeless facts. "We met on Tuesday" versus "the team meets on Tuesdays" — different storage and update rules.

**Q: How do facts get updated when they change?** A: Versioned facts with provenance and timestamps; new facts supersede old, conflicts flagged, retrieval prefers current and says when a fact changed.

**Q: What should never be auto-remembered?** A: Secrets, credentials, sensitive personal data without consent, and unverified claims from untrusted tool output.

**Q: How do you evaluate memory?** A: Recall accuracy on questions about past sessions, stale-fact error rate, and task success with memory on versus off.

**Q: Where does procedural memory live?** A: Reviewed skill files and templates, versioned like code — not auto-extracted from chats.

## Cheat sheet

- Working = context window; episodic = dated events; semantic = distilled facts; procedural = skills.
- Every stored memory: provenance, timestamp, confidence, tenant isolation.
- Retrieval with relevance thresholds; irrelevant memory is worse than none.
- Facts supersede, never silently overwrite; conflicts surfaced.
- Procedural updates go through review; episodic append-only.
- Forgetting is a feature: TTLs, deletion, decay.
