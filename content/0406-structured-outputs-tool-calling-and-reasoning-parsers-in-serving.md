---
title: Structured outputs, tool calling and reasoning parsers in serving
group: 17 · Latest AI systems design
order: 406
---
# Structured outputs, tool calling and reasoning parsers in serving

## Definition
Structured-output serving constrains model generation to a formal schema — JSON Schema, regex, or grammar — so outputs parse reliably into typed data. Tool calling is the structured-output special case where the model emits function names and arguments for the harness to execute. Reasoning parsers separate a model's thinking content from its final answer in the serving layer, exposing each through the API appropriately. All three are correctness-critical seams between probabilistic generation and deterministic software.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| model output       |     | structured/tool    |     | validated          |
|                    | --> | parser             | --> | JSON/tool call     |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- repair or reject ----+
```

## Intuition
Downstream code cannot consume "probably JSON". Constrained decoding moves format compliance from hope (prompting) to guarantee (masking invalid tokens during sampling), at some cost in flexibility and occasionally quality. Tool calling adds semantics: the right function, valid arguments, and a harness that validates before executing. Reasoning parsers decide what users and logs see of the model's internal process.

## How it works / Formal theory
Constrained decoding mechanics: a grammar/schema compiles to a finite-state machine or pushdown structure; at each step, tokens that cannot lead to a valid completion are masked (logit bias to -inf) before sampling. Engines integrate libraries such as XGrammar, Outlines or llguidance; vLLM/SGLang expose guided JSON/regex/choice. Costs: grammar compilation per schema (cache it), per-step mask computation (must overlap GPU work to avoid TPOT inflation), and interaction with speculative decoding and batching (different requests, different grammars).

Design choices: strict schema vs loose (required fields only, additionalProperties), enum constraints for classification, string pattern constraints, numeric ranges. Over-constraining harms quality: forcing early commitment to a field order or format can degrade reasoning; letting the model reason first, then emit structured output, usually beats schema-first. Also plan for semantic validity beyond syntax: schema-valid arguments can still be wrong (valid date, wrong date) — harness validation and confirmation gates remain necessary.

Tool calling serving: model emits tool name + JSON arguments (native function-calling format or parsed from text); server validates against tool schemas, returns tool_calls to client or executes via harness; tool results return as messages; parallel tool calls and tool-choice controls (auto/none/required/specific) shape behaviour. Streaming partial tool arguments requires incremental JSON parsing on the client.

Reasoning parsers: models emit think blocks or channel markers; the server splits reasoning_content from content, optionally stripping reasoning from history to save context, and ensuring reasoning tokens are billed/accounted correctly. Parser bugs leak chain-of-thought to users or swallow final answers — test with truncated generations (max_tokens hit mid-think) and malformed markers.

```
constrained step: logits -> mask invalid tokens (grammar state) -> sample -> advance state
guarantee: syntactic validity; NOT semantic correctness
```

## Worked example
Hypothetical: an invoice-extraction API moves from prompt-only JSON (94% parse rate, retry loop for failures) to grammar-constrained decoding with a cached compiled schema. Parse rate becomes 100%, retries vanish, p95 latency falls 18% despite mask overhead, and cost per document drops 22%. Two quality guards: field-order in the schema is arranged so identifying fields precede totals (letting the model ground before computing), and a semantic validator checks line items sum to total, routing mismatches to a review queue (1.8% of documents) instead of trusting schema validity. Tool-calling variant for the same platform validates arguments against per-tool schemas and rejects unknown fields, catching a class of hallucinated parameters before execution.

Operationally, schema and tool-definition changes are API changes: version them, test old clients against new schemas, and monitor structured-output failure classes (truncation at max tokens is the most common silent breaker — a schema-valid prefix that never completes). Set max-token budgets with schema size in mind, and design consumers to handle partial/streamed structures explicitly. Metrics per schema — completion rate, validator rejection rate, repair frequency — reveal where schemas fight the model.

## Comparisons & trade-offs
| Approach | Format guarantee | Quality impact | Overhead | Use when |
|---|---|---|---|---|
| Prompt-only | None | None | Retries on failure | Human-read output |
| JSON mode | Valid JSON, not schema | Minimal | Low | Loose structure |
| Grammar-constrained | Schema-valid | Possible if over-constrained | Mask computation | Machine-consumed output |
| Post-hoc repair | Best effort | None | Parser complexity | Legacy, tolerant consumers |
| Native tool calling | Schema-checked calls | Trained behaviour | Harness validation | Agent actions |

## Failure modes & traps
- Schema-valid but semantically wrong output trusted without validation.
- Over-constrained schemas forcing premature commitment, degrading reasoning quality.
- Grammar compilation per request destroying TTFT; cache compiled schemas.
- Mask computation on CPU serialising decode steps, inflating TPOT.
- Reasoning parser leaking think content to end users or into stored history.
- Tool arguments streamed and executed before complete JSON validation.

## Interview follow-ups
**Q: How does constrained decoding work?** A: Grammar state machine masks tokens that cannot lead to valid output at each sampling step; guarantees syntax, not semantics.
**Q: Quality risks of strict schemas?** A: Field-order commitment and format pressure can hurt reasoning; reason first, structure after; keep schemas as loose as consumers allow.
**Q: Tool-call safety in serving?** A: Schema validation, unknown-field rejection, argument bounds, harness confirmation for irreversible actions.
**Q: Reasoning parser edge cases?** A: Truncation mid-think, missing markers, reasoning in history/billing, leakage to users.
**Q: Performance overhead sources?** A: Grammar compile (cache), per-step mask computation (overlap with GPU), interaction with speculation/batching.

## Cheat sheet
- Constrained decoding masks invalid tokens per grammar state: syntax guaranteed, semantics not.
- Cache compiled grammars; overlap mask computation; watch TPOT.
- Reason first, structure after; loosen schemas to consumer needs.
- Validate tool arguments in harness; schema-valid ≠ safe to execute.
- Reasoning parsers: split think/answer, handle truncation, prevent leakage.
