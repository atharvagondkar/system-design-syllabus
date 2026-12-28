---
title: OpenTelemetry GenAI semantic conventions and OpenInference
group: 17 · Latest AI systems design
order: 391
---
# OpenTelemetry GenAI semantic conventions and OpenInference

## Definition
OpenTelemetry (OTel) GenAI semantic conventions are the standardised attribute and span naming scheme, maintained within the OpenTelemetry project, for instrumenting generative-AI operations: model calls, embeddings, agent invocations, tool executions and related events. OpenInference is an open specification (from Arize) defining span kinds and attributes for LLM applications — LLM, CHAIN, RETRIEVER, TOOL, AGENT, EMBEDDING, RERANKER — with instrumentations for common frameworks. Both aim at vendor-neutral AI observability: emit once, analyse in any compliant backend.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| instrumented app   |     | OTel GenAI         |     | collector/backend  |
|                    | --> | conventions        | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- OpenInference views ----+
```

## Intuition
Without conventions, every framework invents attribute names — tokens here, usage there, model_name vs llm.model — and every dashboard, alert and cost report breaks when you switch libraries or vendors. Semantic conventions are the contract that makes traces portable and comparable, the same role HTTP semantic conventions play for web services.

## How it works / Formal theory
OTel GenAI conventions (evolving; historically under gen_ai.*) define spans such as chat/completion operations with attributes like gen_ai.system (provider), gen_ai.request.model, gen_ai.response.model, gen_ai.usage.input_tokens, gen_ai.usage.output_tokens, gen_ai.request.temperature, plus events for prompt/completion content where recording is enabled, and newer conventions for agent and tool spans (gen_ai.agent.*, gen_ai.tool.*). The conventions have been under active revision, including metric instruments for token usage and operation duration; pinning the convention version your instrumentation emits, and mapping at ingestion, protects dashboards from churn.

OpenInference defines span kinds via openinference.span.kind and attributes such as llm.model_name, llm.token_count.prompt/completion/total, input.value/output.value, retrieval.documents, tool.name and embedding vectors metadata. Its instrumentors wrap frameworks (LangChain, LlamaIndex, OpenAI client, etc.) and export OTLP to any backend.

Practical architecture: instrument with one convention set (or dual-emit during migration), export via OTLP to a collector that redacts, samples and routes, then store in a trace backend. Content capture (prompts/completions) is opt-in and separately controlled because of privacy; metadata-only mode still gives cost/latency/error observability. Map custom business attributes (tenant, feature, prompt version, experiment arm) in your own namespace to avoid colliding with standard keys.

Key design decisions: which convention (ecosystem support vs stability), content capture policy, sampling at collector vs SDK, cardinality discipline (never put user ids or free text in metric labels; keep them as span attributes), and schema versioning with ingestion-time translation so historical queries keep working.

```
span: chat gpt-x
  gen_ai.system = openai
  gen_ai.request.model = <requested>
  gen_ai.response.model = <served>
  gen_ai.usage.input_tokens = 8214
  gen_ai.usage.output_tokens = 410
  app.prompt_version = support_v37      # custom namespace
  app.tenant_tier = enterprise
```

## Worked example
Hypothetical: a platform team supports six product teams using three agent frameworks. Each emits different attribute names; the central cost dashboard undercounts two teams by 40%. Standardisation project: all services emit OTel GenAI conventions via shared SDK wrappers, collector translates legacy attributes during a 6-week migration, content capture disabled by default with per-team opt-in and redaction. Result: one cost/latency/error dashboard across providers, model-migration comparisons become trivial (same attributes, different gen_ai.response.model), and switching trace backends is a collector config change rather than a re-instrumentation project. The team pins convention version in the wrapper and adds contract tests that fail CI if required attributes disappear.

Migration strategy matters in practice: dual-emit old and new attribute names during transition, translate at the collector so backends see one schema, and set a removal date for legacy keys. Dashboards and alerts should reference the standard names only, with contract tests in CI asserting required attributes (model, token counts, operation name, error status) on synthetic requests for each framework in use. When a framework instrumentor lags the convention, a thin wrapper in shared platform code is preferable to every team patching spans differently.

## Comparisons & trade-offs
| Aspect | OTel GenAI conventions | OpenInference | Vendor-proprietary SDK |
|---|---|---|---|
| Governance | CNCF/OpenTelemetry | Open spec, Arize-led | Single vendor |
| Span kinds | Operation-based, evolving | Explicit LLM/TOOL/AGENT kinds | Vendor-defined |
| Portability | Any OTLP backend | Any OTLP backend | Lock-in risk |
| Maturity | Stabilising, churn possible | Widely instrumented | Polished UX, closed schema |
| Content capture | Event-based, opt-in | input/output.value attributes | Built-in, check privacy |

## Failure modes & traps
- Assuming conventions are frozen: attribute renames during stabilisation break dashboards unless version-pinned and translated at ingestion.
- Emitting prompts/completions by default into a shared backend without redaction or access control.
- High-cardinality metric labels (user id, session id) exploding metrics storage.
- Dual-emitting two schemas indefinitely, doubling cost and confusing queries.
- Instrumenting only model calls and missing tool/retriever/agent spans, losing the causal tree.
- No contract tests, so a framework upgrade silently drops token attributes and cost reporting flatlines.

## Interview follow-ups
**Q: Why not just use a vendor SDK?** A: Portability and comparability; OTLP + conventions let you change backends and compare providers without re-instrumenting. Vendor UX can still sit on top.
**Q: OTel GenAI or OpenInference?** A: Follow your framework/backend support; OTel is the long-term standard, OpenInference has mature instrumentors and explicit span kinds today. Collector translation bridges them.
**Q: What do you record by default?** A: Metadata — model, tokens, latency, status, versions, tenant tier. Content only with opt-in, redaction and retention limits.
**Q: How do you survive convention churn?** A: Pin versions in shared wrappers, translate at the collector, contract-test required attributes in CI.
**Q: Metrics vs spans for tokens?** A: Both: metrics for aggregate cost/alerting with low-cardinality labels, spans for per-task attribution and forensics.

## Deep dive — derivations, edge cases and decision rules

### Capacity is an attribute-design problem

Treat a trace as a billable data structure before treating it as a debugging aid. If a service emits $S$ spans per task, each span carries $A$ attributes averaging $b$ encoded bytes, and the collector retains a fraction $r$ after sampling, daily retained volume is approximately

$$
V_{\text{day}} \approx N_{\text{tasks}}\,S\,r\,(c_{\text{span}}+A b)+V_{\text{content}},
$$

where $c_{\text{span}}$ covers ids, timestamps, names and status. The convention choice enters through $A$ and $V_{\text{content}}$: standard metadata is compact and predictable, whereas prompt and completion payloads dominate everything else. Metric cardinality has a sharper edge. A token-usage histogram labelled by provider, model, operation, feature and tenant tier multiplies series counts; adding a session or user identifier does not merely add storage, it makes the number of series grow with the user population, so aggregation stops compressing.

Consider a hypothetical clinical dictation product handling 1.8 million notes per day. One note creates nine spans: workflow, retrieval, two model calls, three tools, a guardrail check and an export step. At roughly 700 bytes of metadata per span, unsampled metadata is $1.8\times10^6\times9\times700\approx11.3$ GB per day before replication and indexing. Enabling message content on only the two model spans, averaging 9 KB in and 1.2 KB out, adds about 36.7 GB daily, more than tripling ingest while contributing nothing to cost or latency dashboards. Sensitivity is asymmetric: halving span count saves 5.7 GB, but moving content capture from all traffic to a 2% diagnostic sample saves roughly 36 GB. Conversely, if average note length doubles, metadata barely moves while content volume doubles, so a budget approved on a pilot corpus silently expires.

The same arithmetic governs migration. Dual-emitting two schemas for six weeks is not free: if legacy and standard attributes overlap on 60% of bytes, ingest rises by about that fraction on affected spans, and query layers may double-count tokens unless one schema is marked authoritative per service and date. A cutover ledger recording emitter version, convention version and authoritative attribute set prevents a finance dashboard from summing both copies during overlap.

Edge cases are mostly accounting traps. Parent agent spans often aggregate child token usage; summing every span therefore double-counts. Cached input tokens may be a subset of total input tokens rather than an addition, and reasoning tokens may already sit inside output usage, depending on provider and convention version. Streaming calls can end with a partial usage record after client disconnect, embeddings have input but no generated output, and a retried HTTP attempt inside one logical operation should not look like two user tasks. Tool spans can also outlive their parent when asynchronous work continues after the response, producing orphaned traces that backends render misleadingly.

Decision rules follow from those failure shapes. If a field is needed for cost, alerting or slicing, then emit it as a low-cardinality standard attribute or metric label and contract-test it. If a field identifies a person, session or document, then keep it off metric labels and pseudonymise it on spans. If content capture is enabled, then require a named purpose, redaction, short retention and a sampling rate justified by the volume equation. If two schemas coexist, then translate at the collector, declare one authoritative source for token sums, and set a removal date before dual emission begins.

A subtler derivation concerns query correctness under schema evolution. Suppose 70% of traffic emits a renamed token attribute while 30% still emits the legacy name, and a dashboard sums only the new key. Reported tokens fall 30% overnight with no real change, and cost alerts fire on a bookkeeping artefact. The defence is a completeness metric: fraction of model spans carrying each required attribute, segmented by emitter version, with an alert when completeness drops below, say, 99%. If completeness falls, then treat token totals as untrusted until translation catches up, because a silent schema gap is indistinguishable from a genuine usage collapse in aggregate charts.

### Sources
- [OpenTelemetry GenAI semantic conventions repository](https://github.com/open-telemetry/semantic-conventions-genai)
- [OpenInference semantic conventions specification](https://github.com/Arize-ai/openinference/blob/main/spec/semantic_conventions.md)

## Cheat sheet
- Conventions standardise span/attribute names so traces are portable across frameworks/vendors.
- OTel GenAI: gen_ai.* attributes, OTLP export, still stabilising — pin and translate.
- OpenInference: explicit span kinds (LLM/TOOL/AGENT/RETRIEVER), broad instrumentors.
- Content capture opt-in + redaction; custom attributes in your own namespace.
- Contract-test instrumentation; cardinality discipline on metric labels.
