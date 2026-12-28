---
title: MCP sampling, elicitation and roots (and their deprecation path)
group: 17 · Latest AI systems design
order: 334
---
# MCP sampling, elicitation and roots (and their deprecation path)

## Definition
Sampling, elicitation, and roots are MCP's client-side capabilities: sampling lets a server request a model completion through the host; elicitation lets a server ask the user for structured input via the host; roots declare filesystem boundaries the host grants a server. Precision matters here: in revision 2026-07-28, roots, sampling and protocol logging are formally deprecated (SEP-2577, minimum twelve-month window), while elicitation is not deprecated — its server-initiated request form is replaced by MRTR `input_required` results. Callbacks complicate stateless scaling, consent, and security review, which is why the direction is client-driven multi-round-trip plus explicit per-request context. Designing with them today means using them defensively and planning migration.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| MCP server         |     | MRTR               |     | host: user/model   |
|                    | --> | input_required     | --> | input              |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- sampling/roots deprecated ----+
```

## Intuition
Each feature is a server reaching back into the host: sampling borrows the user's model (and budget), elicitation borrows the user's attention, roots borrow the user's filesystem. All three invert the usual trust direction, which is why hosts gate them with consent and why the protocol is moving toward explicit, client-driven flows where the host stays in control of model calls, user prompts, and file access.

## How it works / Formal theory
Sampling: server sends a sampling/createMessage request with messages, model preferences (hints, cost/speed/intelligence priorities), and token limits; the host may fulfil with its model, possibly after user approval, and returns the completion. Legitimate uses: a server summarising its own retrieved data, agentic servers that need reasoning mid-tool. Risks: cost amplification (server spends user's tokens), recursive loops (sampling that triggers tools that sample), prompt injection through server-crafted messages, and data exfiltration into server-visible prompts. Controls: per-server sampling budgets/rate limits, user consent, model allowlists, logging, and recursion depth caps.

Elicitation: server requests structured input with a JSON Schema (form mode) or directs the user to a URL (URL mode for sensitive flows like OAuth/payment, so secrets never pass through the server or model). The host renders the form; the user accepts, declines, or cancels; values return to the server. Risks: phishing-like prompts impersonating the host, over-collection of personal data, consent fatigue. Controls: host-branded UI clearly attributing the requesting server, schema restrictions (no password fields in form mode), and decline paths that tools handle gracefully.

Roots: host declares URI roots (typically file:// directories) the server may operate within; servers query roots/list and receive change notifications. Roots are advisory unless the server enforces them — a malicious or buggy server can ignore roots, so real enforcement needs OS sandboxing/permissions, with roots as the declared contract. Deprecation direction: pass relevant context explicitly per request, use MRTR input_required for user/model input, and treat filesystem scope as host-enforced sandbox policy rather than protocol negotiation.

```
sampling:    server -> host: createMessage(messages, prefs) ; host approves/budgets
elicitation: server -> host: elicit(schema | url) ; user accepts/declines/cancels
roots:       host -> server: [file:///workspace/project] ; advisory without sandbox
migration:   MRTR input_required + explicit context + host-enforced sandboxing
```

## Worked example
Hypothetical: a data-analysis MCP server uses sampling to summarise query results before returning them, elicitation to ask which date range and output format the user wants, and roots to confine CSV exports to the project folder. Host policy: sampling capped at 20k tokens/day for this server with per-request approval above 2k tokens; elicitation forms labelled with the server name; exports enforced by launching the server in a sandbox with only the root mounted writable. Migration plan: replace sampling with returning raw results for the host model to summarise (or MRTR sampling requests), elicitation with input_required schemas, roots with explicit path arguments validated against host policy. Behaviour preserved, callback surface removed.

## Comparisons & trade-offs
| Capability | Value | Main risk | Replacement direction |
|---|---|---|---|
| Sampling | server-side reasoning, agentic tools | cost, loops, injection | host model summarises; MRTR |
| Elicitation (form) | structured user input mid-tool | phishing UX, over-collection | not deprecated; MRTR input_required schema |
| Elicitation (URL) | secrets stay out of band | redirect trust | keep pattern, explicit flows |
| Roots | declared FS scope | advisory, unenforced | sandbox + explicit paths |
| Server-initiated requests generally | interactive tools | stateless scaling, consent | client-driven multi-round-trip |

## Failure modes & traps
Unbounded sampling letting a server burn user budget or loop recursively. Elicitation forms collecting credentials that should use URL mode. Roots treated as a security boundary while the server process has full filesystem access. Consent prompts so frequent users approve reflexively. Servers that hard-require optional client capabilities and break on hosts that decline them — capability checks and graceful degradation are mandatory. Building new products on deprecated callbacks without a migration path.

## Interview follow-ups
**Q: Server wants an LLM summary — sampling or return data?** A: Prefer returning data for the host model; sampling only with budgets, consent, and loop caps, or via MRTR.
**Q: Collect an API key from the user mid-tool?** A: URL-mode elicitation to a trusted page; never form fields through the model/server path.
**Q: Do roots secure the filesystem?** A: No — advisory contract; enforce with sandboxing, permissions, and path validation.
**Q: Host declines elicitation — tool behaviour?** A: Degrade: use defaults, return a clear error the model can relay, never block indefinitely.
**Q: Migration strategy off callbacks?** A: MRTR input_required for input/sampling, explicit context per request, host-enforced sandbox scope.

## Deep dive — derivations, edge cases and decision rules

### Borrowing model, attention and filesystem, priced

Each legacy client capability consumes a different host resource, and each has a compounding failure shape. Sampling consumes tokens: if one sampled completion can trigger tool calls that sample again with branching factor $b$ and depth $d$, worst-case completions grow as

$$
N_{\mathrm{sample}}=\sum_{j=0}^{d} b^{j}=\frac{b^{d+1}-1}{b-1}\quad (b>1)
$$

so modest branching explodes quickly. Elicitation consumes human attention, and its cost is behavioural: every prompt trains the user either to read carefully or to click through, so prompt frequency degrades the value of future prompts. Roots consume neither, but they create a false sense of boundary, because a declaration the server may ignore has enforcement value exactly zero unless the host also sandboxes the process. The 2026-07-28 direction follows from these prices: sampling and roots are deprecated with a long window, elicitation survives but moves into client-driven MRTR `input_required` results, and filesystem scope becomes host-enforced policy rather than negotiated advice. Designing today means budgeting all three resources explicitly while the migration completes.

### A contract-review server under three budgets

Consider a hypothetical legal contract-review server that, in a legacy design, samples the host model to summarise each clause, elicits the governing jurisdiction, and relies on roots to confine exports to a matter folder. A 60-clause contract at 1,500 sampled tokens per clause spends 90,000 tokens before the host model reasons at all. If clause summaries occasionally trigger a comparison tool that samples again, with $b=2$ and depth capped at $d=3$, the multiplier is $1+2+4+8=15$ in the worst branch, which is why a depth cap without a token budget is theatre. Sensitivity: returning clause text for the host model to summarise, or batching ten clauses per sampling request, cuts requests from 60 to 6 and lets the host apply its own caching; but if clauses average 4,000 tokens of raw text, returning everything costs 240,000 context tokens, worse than sampling. The crossover depends on compression ratio: sampling wins only when summary tokens plus overhead stay well below raw text the host would otherwise ingest. Jurisdiction, by contrast, is a single elicitation with a closed enum, cheap attention spent once, and exports need a sandbox mount, not a root declaration.

### Misuse patterns to design against

A server can craft sampling messages that embed instructions aimed at the host model, turning a summarisation request into an injection channel; the host should treat sampled prompts as untrusted content and log them. Elicitation forms that mimic host security dialogs are phishing with better typography, so attribution, restricted schemas, and URL mode for secrets are load-bearing. Declined or cancelled elicitation must be a normal branch, because a tool that errors opaquely teaches the model to retry and re-prompt. Roots fail in both directions: a server ignoring them escapes scope, while a host declaring stale roots after a folder move breaks legitimate work. Capability absence is another edge: hosts that never supported sampling will simply refuse, and a server hard-requiring it is undeployable there. During deprecation, dual-path code doubles the test matrix, which argues for migrating the highest-risk capability first.

### Migration thresholds

- If sampled tokens per task can exceed a per-server daily budget you set in advance, then return data for the host model or move the request to MRTR with explicit approval.
- If sampling recursion depth would exceed 2, then refuse server-side; branching arithmetic makes deeper caps meaningless without token accounting.
- If elicited data is a secret, credential, or payment detail, then use URL mode or an out-of-band flow, never a form field passing through model-visible content.
- If filesystem confinement actually matters, then enforce it with sandbox mounts and path validation, and treat roots only as documentation of intent.
- If a capability is deprecated in the current revision, then build new features on its replacement and keep the legacy path behind a flag with a removal date.

### Sources
- [The 2026-07-28 MCP specification announcement](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
- [Model Context Protocol architecture overview](https://modelcontextprotocol.io/docs/draft/learn/architecture)

## Cheat sheet
- Sampling = server borrows model/budget: cap tokens, consent, depth limits.
- Elicitation = server borrows user attention: attribute UI, URL mode for secrets.
- Roots = declared scope, not enforcement; sandbox for real boundaries.
- Deprecation path: MRTR + explicit context + host control.
- Optional capabilities must degrade gracefully when declined.

## Primary sources


- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
