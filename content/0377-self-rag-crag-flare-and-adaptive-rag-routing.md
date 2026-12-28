---
title: Self-RAG, CRAG, FLARE and adaptive RAG routing
group: 17 · Latest AI systems design
order: 377
---
# Self-RAG, CRAG, FLARE and adaptive RAG routing

> 17.4 The RAG family: types & when each wins · Priority P1

## Definition

Adaptive RAG variants that decide *whether and how* to retrieve based on the model's own assessment. **Self-RAG** trains the model to emit reflection tokens: whether retrieval is needed, whether retrieved passages are relevant, whether the generation is supported, and overall utility — retrieval and critique become part of generation. **CRAG** (Corrective RAG) evaluates retrieved documents with a lightweight evaluator; if confidence is low, it triggers corrective actions — web search, query refinement, knowledge refinement — before generating. **FLARE** (Forward-Looking Active Retrieval) monitors generation confidence token by token; when the model is about to produce low-probability content, it pauses, formulates a query from the upcoming sentence, retrieves, and regenerates that segment grounded. **Adaptive routing** is the umbrella: classify query complexity and route to no-retrieval, single retrieval, or iterative retrieval accordingly.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| query router       |     | Self-              |     | retrieve or        |
|                    | --> | RAG/CRAG/FLARE     | --> | generate           |
|                    |     | check              |     |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- corrective loop ----+
```

## Intuition

Always-retrieve wastes cost and can hurt: irrelevant chunks distract the model on questions it already knows. Never-retrieve hallucinates on questions needing facts. The adaptive insight is that retrieval need varies per question and even per sentence — a model may know the first paragraph and need sources for the third. Self-RAG bakes the judgement into the model, CRAG bolts an evaluator onto the pipeline, FLARE watches confidence during generation. All three try to spend retrieval only where uncertainty lives.

## How it works

**Self-RAG:** fine-tuned model generates special tokens: `[Retrieve]` or not; per passage `[Relevant]`/`[Irrelevant]`; `[Supported]`/`[Partially supported]`/`[No support]` for its own output; `[Utility]` score. Inference can segment generation, retrieve on demand, and select among candidate continuations using reflection scores. Strength: integrated judgement. Cost: requires a specially trained model; not a prompt trick on arbitrary APIs.

**CRAG:** retrieval evaluator scores document relevance/confidence into three bands: correct (proceed, with knowledge refinement — decompose documents into strips, filter irrelevant), ambiguous (combine internal + external search), incorrect (discard, fall back to web search with rewritten query). The evaluator is a small fine-tuned model; the pipeline stays modular.

**FLARE:** generate sentence by sentence; if token probabilities in a sentence fall below a threshold, treat the sentence as a query (or mask low-confidence tokens), retrieve, regenerate the sentence conditioned on evidence. Active retrieval during long-form generation.

```
Self-RAG: model emits [Retrieve]/[Relevant]/[Supported] tokens; critique inside generation
CRAG: evaluator bands retrieval confidence -> proceed+refine | ambiguous: add web | incorrect: web search
FLARE: sentence confidence < threshold -> retrieve with sentence as query -> regenerate grounded
Adaptive routing: complexity classifier -> no retrieval | single | iterative/agentic
```

**Adaptive routing** in production often subsumes the others pragmatically: a classifier (or heuristics + confidence signals) routes factoid/known questions to direct answer, standard questions to single-pass RAG, complex ones to iterative/agentic retrieval — measurable per route.

## Worked example

Hypothetical: a mixed-traffic assistant. 40% of questions are general knowledge the model answers reliably; 45% need internal documents; 15% are complex multi-hop. Always-retrieve pays retrieval+rerank on 100% and occasionally degrades general answers with irrelevant internal chunks. Adaptive routing: general → direct (with a faithfulness caveat), document → single-pass hybrid RAG, complex → agentic loop. Hypothetical blended latency falls ~35% and cost ~30%, while document-question accuracy holds because routing recall for that class is measured and tuned. CRAG-style correction on the document route: when the evaluator bands retrieval "incorrect" (say 8% of cases), fall back to broader search instead of generating from junk — converting silent wrong answers into slower right ones.

## Comparisons & trade-offs

| Approach | Decision point | Needs trained model? | Strength | Weakness |
|---|---|---|---|---|
| Self-RAG | Inside generation, reflection tokens | Yes — fine-tuned | Integrated retrieve/critique | Model lock-in |
| CRAG | Post-retrieval evaluator | Small evaluator model | Corrects bad retrieval, modular | Evaluator quality bounds gains |
| FLARE | During generation, confidence | No (logprobs needed) | Per-sentence grounding | Long-form only; logprob access |
| Adaptive routing | Pre-retrieval classifier | Classifier or heuristics | Simple, measurable per route | Routing errors |
| Always-retrieve | None | No | Simple, predictable | Cost, distraction on known answers |

## Failure modes & traps

- **Confidence miscalibration:** model certainty is a weak proxy for correctness; thresholds must be validated against labelled outcomes.
- **Router recall failures:** document-needing questions routed to direct answer hallucinate; tune routing for recall on the retrieval class.
- **CRAG evaluator drift:** evaluator trained on one corpus misjudges another; revalidate per domain.
- **FLARE without logprobs:** many APIs do not expose token probabilities; check feasibility before designing around it.
- **Self-RAG model lock-in:** reflection tokens require the trained model; swapping models loses the mechanism.
- **Adaptive complexity without measurement:** routes must each show quality/cost wins on eval slices.

## Interview follow-ups

**Q: What problem do adaptive methods solve?** A: Retrieval need varies per question and sentence; always-retrieve wastes cost and distracts, never-retrieve hallucinates.

**Q: Self-RAG versus CRAG?** A: Self-RAG bakes retrieve/critique judgement into a fine-tuned model via reflection tokens; CRAG adds a modular evaluator that corrects bad retrieval with fallback search.

**Q: How does FLARE decide to retrieve?** A: Low token confidence in the sentence being generated triggers retrieval using that sentence as the query, then grounded regeneration.

**Q: Practical production version?** A: Adaptive routing by complexity class with per-route evals, plus CRAG-style correction when retrieval confidence is low.

**Q: Key risk across all of them?** A: Miscalibrated confidence/router errors sending fact-needing questions down no-retrieval paths.

## Deep dive — derivations, edge cases and decision rules

### Trigger probability is a sentence-length effect

FLARE-style retrieval fires when the minimum token probability in a drafted sentence falls below $\theta$. If token confidences were independent and each had probability $r$ of dipping under that threshold, a sentence of $L$ tokens would trigger with probability

$$
P(\mathrm{retrieve}\mid L)=1-(1-r)^L.
$$

Independence is false for real text, yet the expression exposes a design bias: long sentences trigger more often even at equal per-token uncertainty. With $r=0.03$, retrieval fires for $26\%$ of 10-token sentences but $60\%$ of 30-token sentences. Raising $\theta$ increases $r$; shortening the generation unit lowers $L$. CRAG has an analogous calibration issue at document level. Let evaluator score $s$ estimate $P(\mathrm{usable}\mid s)$. The rational band boundary is not a round number such as $0.5$; it is where expected loss from answering with weak evidence equals fallback search cost plus delay. Self-RAG reflection tokens move that decision inside the model, but their operating point still needs external validation because token frequency is not automatically a calibrated probability.

### Routing a clinical-guideline assistant

Imagine a hypothetical assistant answering 60,000 monthly questions about internal clinical guidelines. A router sends $30\%$ directly to generation, $55\%$ to single-pass retrieval and $15\%$ to iterative retrieval. Hypothetical unit costs are USD 0.004, USD 0.018 and USD 0.075 respectively, giving a blended USD $0.30(0.004)+0.55(0.018)+0.15(0.075)=0.02235$ per question, or USD 1,341 monthly. Always using iterative retrieval would cost USD 4,500, so routing saves about $70\%$. Now vary router recall for guideline-dependent questions. If $4\%$ of all traffic is wrongly sent direct and those answers carry a $25\%$ unsupported-claim rate, the service creates $60{,}000\times0.04\times0.25=600$ risky answers monthly. Halving that leakage to $2\%$ by moving borderline cases into single-pass retrieval adds only $1{,}200\times(0.018-0.004)=$ USD 16.80, while avoiding roughly 300 risky answers. The sensitivity reverses the usual optimisation: recall on the retrieval-needing class is worth far more than small savings from aggressive direct answering. If iterative share instead grows from $15\%$ to $30\%$ because thresholds are loosened, blended cost rises to USD 0.0309, a $38\%$ increase, with no guarantee of better outcomes.

### Failure shapes specific to adaptivity

A confident but obsolete memorised guideline defeats both direct routing and confidence-triggered retrieval; freshness metadata must override fluency for time-sensitive domains. CRAG's web fallback can import lower-authority material precisely when internal retrieval failed, turning an abstention into a plausible error. Evaluators trained on one specialty may label another specialty's terminology irrelevant, creating systematic under-retrieval for minority slices. FLARE can retrieve for a rare proper noun while missing a confidently stated wrong dosage, because lexical rarity and factual risk are different signals. Adaptive systems therefore need slice-level audits by specialty, language and question age, not one global trigger rate.

### Operating rules

- If a question mentions a versioned policy, dosage, date or jurisdiction, then retrieval is mandatory regardless of router confidence.
- If direct-route leakage on labelled guideline questions exceeds $1\%$, then raise the retrieval threshold even when blended cost rises.
- If CRAG marks evidence incorrect and fallback sources lack approved authority, then abstain with a search summary instead of synthesising from the web.
- If FLARE triggers on more than $45\%$ of sentences in a slice, then inspect sentence segmentation and $\theta$ before blaming corpus quality.
- If a route cannot show a measured quality or cost advantage on its own slice, then merge it into the neighbouring route to reduce decision surface.

Calibration should be refreshed whenever corpus, model or user mix changes, because yesterday's threshold encodes yesterday's uncertainty. Track trigger rate, fallback rate and unsupported-claim rate jointly; a falling trigger rate may signal better routing or silent under-retrieval. Only labelled slice outcomes can distinguish those explanations, so budget annotation for borderline routed cases.

### Sources
- [Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection](https://arxiv.org/abs/2310.11511)
- [Active Retrieval Augmented Generation](https://arxiv.org/abs/2305.06983)

## Cheat sheet

- Self-RAG: reflection tokens, fine-tuned model, critique inside generation.
- CRAG: evaluator bands → refine, supplement, or replace retrieval with web search.
- FLARE: low-confidence sentence triggers retrieval and regeneration.
- Adaptive routing: complexity classes → direct / single / iterative retrieval.
- Calibrate confidence and router recall on labelled data.
- Spend retrieval where uncertainty lives, not uniformly.
