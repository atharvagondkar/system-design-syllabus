---
title: Guardrails: input/output filtering, PII redaction, abuse
group: 15 · AI/ML system design
order: 304
---
# Guardrails: input/output filtering, PII redaction, abuse

> 15.2 RAG, agents & ML platforms · Priority P1

## Definition

Guardrails are the layered controls around an LLM system that filter inputs (prompt injection, abuse, disallowed content), constrain behaviour (policy, scope, tool permissions), and screen outputs (PII leakage, toxicity, hallucinated citations, format violations) before they reach users or downstream systems. Defence in depth is the principle: no single filter is reliable against adversarial users and probabilistic models, so independent layers with measured false-positive/negative rates compose the system.

## Intuition

The model is an untrusted component with a persuasive voice. Guardrails assume some attacks will pass each layer and design so failures are caught, bounded, or harmless: input screening reduces attack surface, least-privilege tools bound damage, output screening catches leakage, and monitoring detects novel abuse patterns. The trade-off is always safety versus false refusals that make the product useless.

## Diagram

```
[User input] --> [Input guardrails: PII, injection, policy] --> [LLM]
[LLM output] --> [Output guardrails: filter, redact] -------> [User]
```

## How it works / Formal theory

Input layer: abuse/rate controls, prompt-injection detection (classifiers, instruction-hierarchy training, delimiting untrusted content), topic/scope classification, PII detection and redaction/tokenisation before prompts reach models or logs. Model layer: system-prompt policy, fine-tuned refusal behaviour, constrained decoding for structured outputs. Output layer: PII/secret scanners (regex + NER + entropy checks for keys), toxicity/policy classifiers, groundedness/citation verification for RAG, format/schema validation with repair-or-reject. Tool layer: authorisation outside the model, approval gates. Each layer priced in latency and error rates:

```
added latency = sum of serial guardrail calls; parallelise independent checks
  streaming conflict: output filtering vs token streaming -> buffer chunks,
  filter incrementally, or accept post-hoc retraction design
false positive cost: legitimate users blocked; measure per segment/language
false negative cost: abuse/leakage incidents; red-team to estimate
PII redaction: detect -> replace with typed placeholders -> (optionally) restore
  in output only for authorised context; logs store redacted form
```

Abuse management extends beyond content: account/key rate limits, anomaly detection on usage patterns, jailbreak pattern mining from logs, graduated enforcement (warn, throttle, ban), and human review queues for borderline cases. Regulatory context (privacy law, sector rules) sets retention and disclosure requirements guardrails must evidence.

## Worked example

Hypothetical: customer-facing assistant with account-data tools. Layers: input classifier flags injection attempts (hypothetical 0.3% of traffic, precision tuned to keep false blocks <0.05%); PII redactor tokenises emails/card numbers in user input before model and logs; tool authorisation ensures the agent can only access the authenticated customer's records regardless of prompt content; output scanner checks for PII not belonging to the session customer, secrets patterns, and policy violations, buffering streamed output in sentence chunks for screening with ~150 ms added latency. Red-team exercise finds indirect injection via uploaded documents; mitigation: document content delimited as data, tool-use policy unchanged by document instructions, approval gate on outbound email tool. Metrics dashboard: block rate, false-positive appeals overturned, injection attempt trends, scanner latency p95 — reviewed weekly, thresholds tuned like product parameters.

## Comparisons & trade-offs

| Layer | Catches | Latency cost | Weakness |
| --- | --- | --- | --- |
| Input classifiers | Injection, abuse, off-scope | 10–100 ms | Evasion, false positives |
| PII redaction | Leakage into model/logs | Low | Detection recall limits |
| System-prompt policy | Casual misuse | None | Not a security boundary |
| Output scanners | PII, toxicity, format | Chunk buffering | Streaming tension |
| Tool authorisation | Damage from any bypass | Low | Needs product integration |
| Human review | Borderline judgement | Minutes–hours | Scale, cost |

## Failure modes & traps

- **Treating system prompt as security**: instructions are not authorisation; enforce permissions in code.
- **Indirect injection** through retrieved/uploaded content — the fastest-growing attack class in RAG/agent systems.
- **False-positive blindness**: guardrails blocking legitimate users (dialects, medical/legal terms) unmeasured by segment.
- **Streaming bypass**: tokens reach user before output filter runs; chunk-buffer or accept and design retraction.
- **PII in logs/traces** while outputs are clean; redaction must cover observability pipeline.
- **Over-blocking then under-monitoring**: thresholds set once, attack patterns evolve; continuous red-teaming and log mining.
- Guardrail latency stacking serially until product feels broken; parallelise and budget.

## Interview follow-ups

**Q: Defence against prompt injection — honest answer?** A: No complete filter exists; layer detection, instruction hierarchy, least-privilege tools, approval gates, and output screening so successful injection has bounded impact.
**Q: PII redaction design?** A: Detect with regex+NER, tokenise with typed placeholders, restore only in authorised output path, store redacted in logs, measure recall on labelled samples.
**Q: Guardrails vs streaming UX?** A: Sentence-chunk buffering with incremental screening; latency budget explicit; high-risk surfaces may not stream.
**Q: Tuning false positives?** A: Appeal/overturn metrics, per-segment block rates, threshold experiments; safety and usability both on dashboard.
**Q: Abuse at scale (bot farms)?** A: Identity/payment friction, rate limits, behavioural anomaly detection, graduated enforcement, cost caps per account.

## Operational notes

Guardrail operations resemble security operations: an on-call path for novel jailbreaks, rapid threshold or blocklist updates without full releases, post-incident reviews for leakage events, and periodic external red-teaming. Appeals data from blocked legitimate users is a quality signal, not a nuisance. Publish internal transparency metrics — block rates, overturn rates, incident counts — so product, legal, and safety teams negotiate thresholds from shared facts rather than anecdotes.

## Cheat sheet

- Defence in depth: input filters, model policy, output scanners, tool authorisation, monitoring.
- System prompt is not a security boundary; permissions enforced in code.
- PII: detect, tokenise, redact logs, restore only where authorised.
- Budget guardrail latency; chunk-buffer streaming for output screening.
- Measure false positives by segment and false negatives by red-teaming.
- Indirect injection via documents/tools is a primary threat model.
