---
title: Citation, grounding and answer-verification design
group: 17 · Latest AI systems design
order: 379
---
# Citation, grounding and answer-verification design

> 17.4 The RAG family: types & when each wins · Priority P0

## Definition

**Citation and grounding design** ensures generated answers are traceable to retrieved evidence: every factual claim maps to a source chunk the user (or auditor) can inspect. **Answer verification** is the checking layer — automated or model-based — that tests whether claims are actually supported by their cited evidence, whether citations exist and resolve, and whether the answer exceeds what sources say. Grounding is a property of the whole pipeline: retrieval supplies evidence with stable IDs, generation cites those IDs per claim, verification enforces the contract, and the UI renders citations as inspectable references.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| retrieved evidence |     | answer + citations |     | verifier           |
|                    | --> |                    | --> | (grounding)        |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- reject unsupported ----+
```

## Intuition

An answer with citations *looks* trustworthy; the design question is whether the citations actually support the claims. Models attach plausible-looking references to statements the source never made, cite the right document for the wrong claim, or blend three sources into a claim none of them supports. Verification exists because citation formatting is easy to fake and support is what matters. The standard to aim for: a sceptical reader clicking any citation finds the exact passage that justifies the sentence.

## How it works

**Evidence identity:** retrieved chunks carry stable IDs, document title, section/page, date, and URL or internal reference. IDs survive reranking, compression, and context assembly unchanged — if compression extracts sentences, each extract keeps its source ID.

**Generation contract:** the model is instructed and formatted to cite per claim (sentence-level), using only provided IDs, and to say "sources do not cover this" rather than answer uncited. Structured output (claim + citation IDs) is easier to verify than free text with bracketed numbers.

**Verification layers:** (1) Mechanical — cited IDs exist, belong to the retrieved set, resolve to real passages. (2) Support checking — an entailment model or LLM judge tests whether the cited passage supports the claim (supported / partially / unsupported), ideally with the passage text, not the whole document. (3) Coverage — factual claims without citations are flagged. (4) Consistency — numbers, dates, and entities in the answer match the evidence exactly (string/numeric checks catch transpositions judges miss).

```
evidence: [{id, doc, section, page, text}] -> generate claims with citation IDs
verify: IDs resolve? claim entailed by cited text? uncited factual claims? numbers match?
policy on failure: regenerate with feedback | drop unsupported claims | answer with caveat | abstain
metrics: citation precision (supported/total), claim coverage, abstention rate
```

**Failure policy** is a product decision: in high-stakes domains, unsupported claims are removed or the answer abstains; in low-stakes, caveats suffice. **UI:** citations render as links/highlights to the exact passage, with document context — a citation the user cannot inspect is decoration. **Eval:** labelled sets measuring citation precision/recall and faithfulness, run on every pipeline change; frameworks such as RAGAS formalise faithfulness and answer-relevance scoring.

## Worked example

Hypothetical: a policy assistant answers 1,000 questions/day. Mechanical checks pass 100% (IDs always resolve — the model only cites provided IDs). Support verification with an entailment judge finds 11% of claims partially supported and 4% unsupported, concentrated in synthesis sentences blending two policies. Policy: unsupported claims trigger one regeneration with verifier feedback; persistent failures drop the claim and add "sources do not fully cover this". Post-policy citation precision rises from 85% to 97% in this illustration, abstention/caveat rate 6%, added latency ~400ms for verification on the answer path. The product trade is explicit: slightly slower, occasionally more hedged answers that auditors can trust — versus fluent answers whose citations are theatre.

## Comparisons & trade-offs

| Layer | Catches | Cost | Limit |
|---|---|---|---|
| Citation formatting only | Missing references | Zero | Support unverified — theatre |
| Mechanical ID checks | Fabricated/unresolvable citations | Milliseconds | Says nothing about support |
| Entailment/judge verification | Unsupported or overstated claims | Model call, latency | Judge errors, calibration |
| Numeric/entity exact checks | Transposed figures, wrong dates | Cheap rules | Only structured facts |
| Human audit sampling | Systematic grounding failures | Reviewer time | Sampling, not per-answer |
| Abstention policy | Unanswerable-from-sources cases | Coverage loss | Threshold tuning |

## Failure modes & traps

- **Citation theatre:** well-formatted references that do not support claims; only support verification distinguishes.
- **Whole-document citations:** citing a 200-page PDF for a sentence; cite chunk/section/page with highlightable passage.
- **Blended-claim citations:** synthesis sentences citing sources that each support only part; verify per claim, split claims.
- **Compression breaking provenance:** extracts losing source IDs during context compression.
- **Judge sycophancy:** verifier approving fluent unsupported claims; calibrate against human-labelled support judgements.
- **No abstention path:** forcing an answer when sources lack coverage manufactures hallucination with citations attached.

## Interview follow-ups

**Q: What makes a citation trustworthy?** A: It resolves to a specific passage that actually supports the claim, verified mechanically and by entailment checking — not merely formatted correctly.

**Q: How do you verify support at scale?** A: Entailment model or calibrated LLM judge per claim against cited text, plus exact checks for numbers/entities, with human audit sampling.

**Q: What happens when verification fails?** A: Regenerate with feedback, drop unsupported claims, caveat, or abstain — policy set by domain stakes.

**Q: Sentence-level or paragraph-level citations?** A: Claim/sentence level; paragraph citations hide which source supports which assertion.

**Q: Key grounding metrics?** A: Citation precision (supported share), claim coverage (cited share), faithfulness, abstention rate — tracked per pipeline version.

## Cheat sheet

- Stable evidence IDs through rerank/compression; cite per claim.
- Verify: IDs resolve, passage entails claim, coverage complete, numbers exact.
- Failure policy: regenerate, drop, caveat, or abstain by stakes.
- UI must let users inspect the exact cited passage.
- Citation precision and coverage are the headline metrics.
- Abstention beats cited hallucination.
