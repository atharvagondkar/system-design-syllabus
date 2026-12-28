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

## Deep dive — derivations, edge cases and decision rules

### Base rates decide whether a blocker is usable
Guardrail quality is governed by prevalence. Let $\pi$ be the fraction of inputs that are truly abusive, $Se$ detector sensitivity, and $Sp$ specificity. Precision among blocked requests is:

$$\text{Precision}=\frac{Se\pi}{Se\pi+(1-Sp)(1-\pi)}$$

With $\pi=0.001$, $Se=0.95$, and apparently excellent $Sp=0.99$, precision is only $0.00095/(0.00095+0.00999)\approx8.7\%$: more than nine of ten blocks hit legitimate users. Raising specificity to $0.999$ lifts precision to about $48.7\%$, while $0.9999$ reaches $90.5\%$. This is why threshold choice cannot be copied between surfaces with different abuse prevalence. Layering helps only when errors are partly independent. Two detectors each missing $10\%$ of attacks yield a combined miss rate near $1\%$ if independent, but if both fail on the same paraphrases, the combined miss rate stays close to $10\%$. Latency composes differently: serial checks add, parallel checks take the maximum plus merge cost, so architecture determines whether defence depth is affordable in a streaming product.

### A children's tutoring assistant, varying attack prevalence
Consider a hypothetical tutoring assistant with $2$ million sessions/day, where safeguarding rules are strict but false refusals frustrate ordinary homework questions. Initially, genuine policy-violating attempts are $\pi=0.0005$, or $1{,}000$ sessions/day. A classifier with $Se=0.92$ and $Sp=0.998$ catches $920$ attacks and falsely blocks about $3{,}998$ legitimate sessions, giving precision near $18.7\%$. Hard-blocking on that signal alone would be indefensible; routing flagged sessions to a safer constrained mode or secondary review fits better. Sensitivity: during a viral jailbreak challenge, prevalence rises to $\pi=0.02$. The same classifier now catches $36{,}800$ of $40{,}000$ attacks and still falsely blocks about $3{,}920$ legitimate sessions, so precision jumps to $90.4\%$ and temporary hard blocking becomes rational. The detector did not improve; the base rate changed. Threshold policy should therefore adapt to measured prevalence, with stricter action during attack waves and gentler handling in normal traffic.

### Evasion and collateral damage
Attackers probe boundaries with encoded text, homoglyphs, split instructions across turns, and content hidden in images or documents, so single-turn text classification misses multi-turn escalation. PII detectors struggle with names that are also common words, addresses in free-form prose, and identifiers split by spaces to defeat regexes. Redaction placeholders can leak structure, revealing that a value was a card number or diagnosis even when the value is hidden. Output scanners may block legitimate quotations of user-supplied text, while allowing paraphrased leakage of the same secret. Language and dialect bias creates unequal false-positive rates, especially for profanity reclaimed in-group or medical vocabulary. Guardrails themselves become an oracle: distinct refusal messages teach attackers which layer triggered, accelerating evasion.

### Decision rules for action, not just detection
If estimated precision at current prevalence is below $50\%$, then do not hard-block solely on that detector; use step-up checks, constrained mode, or human review. If a category involves child safety, credentials, or imminent harm, then block at lower precision because false-negative cost dominates, and record the rationale. If false-positive rate for any language or demographic slice exceeds twice the overall rate, then freeze threshold tightening until the disparity is explained. If output contains a secret pattern with high entropy and a known prefix, then redact even during streaming by buffering enough tokens to complete pattern matching. If indirect content from documents or tools requests a consequential action, then treat it as untrusted data and require authorisation from the principal, never from the document. If attack prevalence rises tenfold within an hour, then switch to the preapproved incident threshold profile and review after $24$ hours.

Appeals and overturns complete the measurement loop. A blocked user who successfully appeals is labelled evidence about false positives, while repeated appeals from coordinated accounts may signal probing. Reviewing overturn rate by category weekly prevents thresholds from drifting toward whichever error type generated the most recent incident or executive complaint.

### Sources
- [OWASP Top 10 for LLM Applications](https://owasp.org/www-project-top-10-for-large-language-model-applications/)
- [Microsoft Presidio documentation](https://microsoft.github.io/presidio/)

## Cheat sheet

- Defence in depth: input filters, model policy, output scanners, tool authorisation, monitoring.
- System prompt is not a security boundary; permissions enforced in code.
- PII: detect, tokenise, redact logs, restore only where authorised.
- Budget guardrail latency; chunk-buffer streaming for output screening.
- Measure false positives by segment and false negatives by red-teaming.
- Indirect injection via documents/tools is a primary threat model.
