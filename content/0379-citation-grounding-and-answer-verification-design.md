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

## Deep dive — derivations, edge cases and decision rules

### A verifier flag is a Bayesian signal, not a verdict

Let $\pi$ be the prevalence of genuinely unsupported claims, $Se$ verifier sensitivity and $Sp$ specificity. Among claims the verifier flags, the share truly unsupported is

$$
P(\mathrm{bad}\mid\mathrm{flag})=\frac{Se\pi}{Se\pi+(1-Sp)(1-\pi)}.
$$

With $\pi=0.04$, $Se=0.90$ and $Sp=0.92$, this posterior is $0.036/(0.036+0.0768)=31.9\%$: most flags are false alarms because unsupported claims are rare. That arithmetic shapes policy. Automatic deletion on every flag would remove many correct claims, while ignoring flags wastes a signal that raises risk eightfold over base rate. A second, independent check changes the picture. If numeric consistency and entailment both flag, and their errors were independent, combined false-positive rate falls toward $(1-Sp_1)(1-Sp_2)$, sharply improving precision. Independence rarely holds when both checks read the same passage, so measured joint error rates matter more than multiplying headline accuracies. Citation recall has a parallel denominator problem: covering $95\%$ of sentences means little if the uncovered $5\%$ contains the recommendation, date or amount on which a decision turns. Weight coverage by claim consequence, assigning higher weights to numbers, obligations and negations than to background description.

### Earnings-call answers under audit

Consider a hypothetical investor-relations assistant answering questions from earnings transcripts and filings. Each answer contains eight factual claims, and traffic is 25,000 answers per month, hence 200,000 claims. Suppose $3\%$ are unsupported before verification: 6,000 claims. A verifier with $Se=0.88$ catches 5,280 and misses 720. At $Sp=0.94$, it also falsely flags $0.06\times194{,}000=11{,}640$ supported claims. If every flag triggers regeneration costing USD 0.03 in model calls, monthly regeneration spend is about USD 508, and user-visible delay affects $8.5\%$ of claims. Sensitivity to specificity dominates: raising $Sp$ to $0.98$ through better passage alignment cuts false flags to 3,880 and regeneration spend to roughly USD 275, without catching one extra bad claim. Raising sensitivity to $0.95$ instead leaves only 300 unsupported claims but barely changes flag volume. Which improvement matters depends on harm: a missed revenue figure may be costlier than delay, favouring sensitivity for numeric claims, while specificity matters for narrative claims where false deletion harms completeness. Human audit sizing follows binomial logic too. Reviewing 400 randomly sampled delivered claims and finding four unsupported gives a $1\%$ estimate with an approximate $95\%$ interval from $0.3\%$ to $2.5\%$, too wide to certify a $0.5\%$ ceiling. Certifying rare failures needs either much larger samples or risk-stratified sampling with reweighting.

### Grounding failures beyond unsupported text

A citation can support a claim literally while omitting a qualifier in the next sentence, such as a forecast caveat or an excluded subsidiary. Temporal grounding fails when last year's filing supports a present-tense statement. Entity grounding fails when two similarly named products share a passage. Comparative claims need both sides cited; one citation for the larger number does not establish the comparison. Negations are especially fragile because entailment models often treat absence of evidence as evidence of absence. Finally, retrieved text itself may be wrong, superseded or maliciously inserted, so provenance quality and document authority remain part of grounding rather than a separate concern.

### Enforcement thresholds

- If a claim contains a number, date, obligation or negation, then require both entailment support and exact entity or value matching.
- If verifier posterior risk for a flagged claim exceeds $50\%$ under measured slice prevalence, then regenerate or drop it automatically.
- If flags are mostly false alarms in a low-prevalence slice, then route them to a second checker instead of blocking delivery.
- If cited evidence predates the question's effective date, then treat support as stale until a current source is found.
- If consequence-weighted coverage falls below $98\%$ for regulated answers, then abstain rather than publishing partially cited prose.

### Sources
- [Enabling Large Language Models to Generate Text with Citations](https://arxiv.org/abs/2305.14627)
- [RAGAS: Automated Evaluation of Retrieval Augmented Generation](https://arxiv.org/abs/2309.15217)

## Cheat sheet

- Stable evidence IDs through rerank/compression; cite per claim.
- Verify: IDs resolve, passage entails claim, coverage complete, numbers exact.
- Failure policy: regenerate, drop, caveat, or abstain by stakes.
- UI must let users inspect the exact cited passage.
- Citation precision and coverage are the headline metrics.
- Abstention beats cited hallucination.
