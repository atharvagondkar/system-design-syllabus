---
title: 'API gateway vs LLM gateway vs MCP gateway: requests vs tokens/cost vs tool calls as the unit of control — placement together, and when to introduce an LLM gateway (AWS/GCP/Azure)'
group: 15 · AI/ML system design
order: 540
---
# API gateway vs LLM gateway vs MCP gateway: requests vs tokens/cost vs tool calls as the unit of control — placement together, and when to introduce an LLM gateway (AWS/GCP/Azure)

> AI system design · three gateways, three different things being counted

## Definition

An **API gateway** controls *requests* at the edge of your services: who is
calling, are they authenticated and authorised, how many requests per second
or per month may they make, and which backend service instance receives each
request. An **LLM gateway** (AI gateway, model gateway) controls *model
traffic*: how many **tokens** and how many **dollars** each caller, team or
tenant may spend, which model or provider serves a call, what happens when
that provider fails, and what prompt/response policy applies. An **MCP
gateway** controls *tool calls*: which agent may invoke which tool, with what
arguments, under whose identity, and with what audit trail. The three are not
competitors and not synonyms; in a mature agent system all three exist at
once, because requests, tokens/cost and tool calls are three different units
of control with three different failure and billing behaviours.

This page is only the contrast, the placement and the introduce/don't-introduce
decision. Each layer's internals are already taught separately — link, don't
re-teach: [API gateway responsibilities](0052-api-gateway-responsibilities.html),
[Multi-model and multi-provider gateway design](0298-multi-model-and-multi-provider-gateway-design.html),
[Rate limiting and fairness for AI APIs](0296-rate-limiting-and-fairness-for-ai-apis.html),
[Model routing and cascading](0294-model-routing-and-cascading-small-to-large.html),
[Prompt caching and semantic caching](0297-prompt-caching-and-semantic-caching.html),
[MCP gateway, registry and tool discovery at scale](0336-mcp-gateway-registry-and-tool-discovery-at-scale.html),
[API gateways per cloud](0437-api-gateways-per-cloud-api-gateway-vs-apigee-api-gateway-vs-apim.html)
and [MCP/A2A gateway placement](0468-mcp-a2a-gateway-placement-and-identity-policy-enforcement-in-cloud.html).
Budget mechanics live in
[LLM budget reservation and settlement](0500-llm-budget-reservation-and-settlement-tpm-admission-when-output-tokens-are-unknown-and-bou.html)
and [Estimate-vs-invoice reconciliation](0501-estimate-vs-invoice-reconciliation-and-chargeback-ledger-for-llm-gateways.html);
the composed latency/cost view is
[Design the end-to-end AI latency and cost budget](0538-design-the-end-to-end-ai-latency-and-cost-budget-composing-retrieval-caching-routing-and-serving-levers.html).

> Provenance and honesty note: this page was prompted by a LinkedIn post
> contrasting API and LLM gateways (Priyanka Todkar, seed link in Primary
> sources; framing only, nothing copied, author claims unverified — her
> other posts funnel to a paid kit, flagged in the creators directory).
> Product claims below were checked against vendor documentation in
> Dec 2026; tiers, licences, regions and GA/preview status move, so
> re-verify before committing an architecture. All prices in the worked
> example are hypothetical and labelled as such.

## Intuition

A classic API request is roughly uniform: a `GET /orders/123` costs about the
same as the next one, finishes in milliseconds, and either succeeds or fails.
Counting requests is therefore a decent proxy for load and for cost, which is
why classic gateway policies — throttles, quotas, usage plans — count
requests. An LLM request breaks every part of that: one call may carry 200
tokens and the next 8,000; it may stream for 30–120 seconds; its output
length (and therefore its final price) is unknown when it starts; a `200`
status at stream start says nothing about how long the meter keeps running;
and two calls with identical token counts can cost very different amounts on
different models or with different input/output mixes. So the request graph
can be perfectly flat while the bill doubles — nothing is broken in the API
gateway, it is simply counting the wrong unit for this traffic. The LLM
gateway exists to count and control the unit that is actually billed:
tokens, priced into dollars, attributed to a team/feature/tenant. The MCP
gateway counts a third unit — tool invocations with side effects — where the
risk is not the bill but an agent calling `delete_record` or
`send_email` outside its authority. Same word "gateway", three different
control problems.

## How it works / Formal framework

**1. The unit-of-control table (the whole contrast in one view).**

| Dimension | API gateway | LLM gateway | MCP gateway |
|---|---|---|---|
| Unit of control | Requests (RPS, requests/month) | Tokens and dollars (TPM, $/day/team) | Tool calls (per tool, per agent, per argument class) |
| Sits in front of | Your services / APIs | Model providers (one or many) | Tool servers (MCP servers, internal APIs as tools) |
| Identity question | Who is the caller? (API key, OAuth, mTLS) | Whose budget? (virtual key → team/tenant/feature) | Acting for whom, with what delegated authority? |
| Routing decision | Which backend instance/version/region | Which model/provider (task, cost, latency, residency) | Which tool server/version; allowlist per agent |
| Rate limit shape | Requests per window, burst | Tokens per minute + $ budget windows | Calls per tool; concurrency on side-effecting tools |
| Failure handling | Retry/health-check to identical backends | Fallback to a *different* model: different price, context limit, quality, safety behaviour | Refuse/queue/approve; a failed tool call may have partially executed |
| Cache | Exact response cache (CDN/edge) | Exact cache + optionally *semantic* cache (similar prompt → stored answer, can be wrong) | Tool-result caching is a DIY pattern, dangerous for side effects |
| Payload inspection | Headers, size, schema, WAF rules | Prompt/response content: PII, injection, guardrails | Tool arguments and results: schema, scope, data egress |
| Observability | Status, latency, request counts | Tokens in/out, $ per request/task, TTFT, model, cache hits | Tool, arguments hash, result size, approval, side-effect audit |
| Classic products | AWS API Gateway, Apigee, Azure APIM, Kong Gateway | LiteLLM, Portkey (now Prisma AIRS AI Gateway), Cloudflare AI Gateway, Kong AI Gateway, Azure AI Gateway / APIM AI policies, Bedrock AgentCore Gateway | MCP gateway/registry products, AgentCore Gateway tool targets, APIM MCP support |

**2. Cost is tokens × price, and price has two sides.** For one call on model
$m$:

$$C = \frac{T_{\text{in}} \cdot p_{\text{in},m} + T_{\text{out}} \cdot p_{\text{out},m}}{10^6}$$

with $T$ in tokens and $p$ the price per million tokens. Output tokens are
typically priced several times input tokens, and $T_{\text{out}}$ is unknown
at admission time — the gateway must *estimate and reserve* before the call
(prompt tokens + a worst case from `max_tokens`) and *reconcile* after the
response reports actual usage. That estimate/reconcile loop, not the routing
table, is what makes token enforcement inherently approximate: concurrent
requests admitted against the same remaining budget can collectively overshoot
it, and vendors document exactly this (Azure APIM notes concurrent requests
can temporarily exceed the limit; AWS AgentCore token limiting is
estimate-then-reconcile, eventually consistent, and fails open on
rate-limit-system errors; LiteLLM warns the crossing request completes).
Teach token limits as *soft caps with bounded overshoot*, never as hard
pre-flight ceilings — the bound is roughly the sum of in-flight reservations:

$$\text{overshoot} \;\lesssim\; \sum_{i \in \text{in-flight}} \left(C_i^{\text{actual}} - C_i^{\text{reserved}}\right)_+$$

Reservation/settlement design is [0500](0500-llm-budget-reservation-and-settlement-tpm-admission-when-output-tokens-are-unknown-and-bou.html);
invoice reconciliation and chargeback are [0501](0501-estimate-vs-invoice-reconciliation-and-chargeback-ledger-for-llm-gateways.html).

**3. A token quota is not a dollar budget.** They look interchangeable and
are not. A quota of 10M tokens spent entirely as input at a hypothetical
\$3/M costs \$30; spent entirely as output at \$15/M it costs \$150 — same
quota, 5× the dollars — and routing the same tokens to a frontier model
instead of a small one multiplies again. Conversely a dollar budget says
nothing about provider TPM headroom: you can be inside budget and still be
throttled by the provider. You need both controls, for different masters:
token limits protect *capacity and fairness* (provider quotas, tenant
isolation), dollar budgets protect *the bill* (team/feature/tenant spend
caps, degrade-vs-block when exhausted). This is visible in the products:
Azure APIM `llm-token-limit` and Apigee `LLMTokenQuota` are token
rate/quota policies, not native dollar budgets; AWS AgentCore token limits
are tokens-per-minute only; dollar budgets are documented for LiteLLM
(USD caps per key/team/user, per-model budgets Enterprise), Portkey/Prisma
AIRS, TrueFoundry, Kong's cost strategy and Cloudflare spend policies.

**4. The boundary has blurred — correct the clean dichotomy.** "API gateways
count requests, LLM gateways count tokens" is true of *classic* policies
(Kong Rate Limiting, Apigee Quota/SpikeArrest, AWS API Gateway usage plans)
and false as a product statement in Dec 2026. Kong, Azure API Management and
Google Apigee all ship token-denominated limits, semantic caching and
prompt/response guardrails *inside* the API-management product: Kong AI Rate
Limiting Advanced (token or cost strategy; AI Gateway Enterprise licence),
Azure APIM `llm-token-limit` / `llm-semantic-cache-*` / `llm-content-safety`
(not on the Consumption tier for token limit and token metrics), Apigee
`LLMTokenQuota` + `PromptTokenLimit` + `SemanticCacheLookup/Populate` +
Model Armor sanitisation (extensible-policy environments; check hybrid
applicability for your deployment). **AWS is the exception:** classic Amazon
API Gateway usage plans throttle and quota by request count only, and AWS
itself warns not to rely on usage plans to control costs — AWS token
governance lives in Bedrock model quotas and in the separate Bedrock
AgentCore Gateway (inference targets, tokens-per-minute). Microsoft likewise
splits a dedicated **Azure AI Gateway** product from AI-gateway
*capabilities* inside APIM, calling the dedicated product the primary path
for its latest AI gateway features while APIM AI workloads remain supported;
Google documents Apigee AI policies as the production path checked, with
Agent Gateway token-management policies in early preview. So the design
question is not "API *or* LLM gateway?" but "which product hosts which
layer, and what does its licence/tier actually include?"

**5. Semantic cache is not a universal LLM-gateway feature.** Kong, Azure
APIM, Apigee, LiteLLM, Portkey/Prisma AIRS and TrueFoundry document semantic
caching — always with prerequisites (embeddings backend, Redis/vector store,
similarity threshold) and correctness risk: Microsoft explicitly warns a
similarity hit can return incorrect, outdated or unsafe responses and
advises tenant partitioning and avoiding it for personalised, regulated,
safety-critical, time-sensitive or tool-side-effect interactions; LiteLLM
warns semantic caching goes badly wrong on agentic traffic. Cloudflare AI
Gateway and Helicone document **identical/exact-match** response caching
only — no semantic cache in the vendor pages checked — and Cloudflare rate
limiting is requests-per-window with cost handled by separate spend
policies, while Helicone custom rate limits are by request count, cost or
custom properties. (Adoption caveats from the same check: Portkey is now
branded Prisma AIRS AI Gateway; Helicone states it is no longer part of
Mintlify and new signups are disabled.) Never write "the LLM gateway will
semantic-cache" into a design without naming the product, the threshold,
the scope keys (tenant/user/locale/model/corpus version) and the
never-cache classes — mechanics in
[0297](0297-prompt-caching-and-semantic-caching.html).

**6. Placement together: a chain at the edge, a loop in the middle.** The API
gateway stays at the edge for all traffic. Behind it, the application/agent
orchestrator calls the LLM gateway for model traffic and the MCP gateway for
tool traffic — those two are *branches*, not a serial chain, and they form a
loop: tool results return into the context, so every MCP call can inflate
the next LLM call's input tokens. Identity must survive both branches: the
edge authenticates the real user, the LLM gateway maps a virtual key to
team/tenant/feature for budget attribution (never one shared provider key
for everyone), and the MCP gateway checks delegated authority per tool.
Provider keys are custodied in the LLM gateway, tool credentials in the MCP
gateway; neither reaches the client or the model.

## Diagram

```text
Client --> API gateway (edge: auth, WAF, request quota, routing)
              |
              v
        App / agent orchestrator
           |                    |
           v                    v
   LLM gateway            MCP gateway
   tokens + $ budget      tool allowlist + delegated auth
   model routing/fallback argument policy + audit
   guardrails, cache      side-effect control
           |                    |
           v                    v
   Model providers        Tool servers (MCP / internal APIs)
   (Bedrock, Gemini,      results return into context
    Foundry, OpenAI...)   --> next LLM call's input tokens
```

## Worked example

Hypothetical prices, labelled as such; the method is the point. A support
assistant makes a flat **100,000 requests/day** in both months — the API
gateway dashboard never moves. Prices: \$3 per 1M input tokens, \$15 per 1M
output tokens.

*Month A — short calls:* 150 input + 50 output = **200 tokens/request**.
Cost per request $= (150 \times 3 + 50 \times 15)/10^6 = \$0.0012$, so
**\$120/day**.

*Month B — a slice drifts heavy:* RAG context, conversation history, tool
schemas and longer reasoning turn some calls into 7,000 input + 1,000 output
= **8,000 tokens/request**, costing
$(7000 \times 3 + 1000 \times 15)/10^6 = \$0.036$ — **30×** a Month-A call.
If *every* request became 8,000 tokens the bill would be \$3,600/day, not
double. But only a small heavy tail is needed to double it: with fraction
$f$ heavy, average cost $= (1-f)(0.0012) + f(0.036) = 0.0024$ gives
$f \approx 3.4\%$. So **~3.4% of requests going from 200 to 8,000 tokens
doubles the bill at a perfectly flat request rate**, while mean tokens per
request only rise from 200 to ~470 — easy to miss if you watch requests or
even mean tokens instead of the token/cost distribution by feature and
tenant. Diagnosis order: split tokens and dollars by feature, tenant, model
and input-vs-output; check context growth (RAG chunk count, history window,
tool-schema bloat), reasoning/output caps, retry amplification (each retry
re-bills the full input), and cache hit rate — then decide controls: input
token caps per route, `max_tokens` discipline, routing the heavy slice to a
cheaper model, per-team dollar budgets with degrade-to-small-model before
hard block, and alerts on cost per successful task, not requests.

## When to introduce an LLM gateway — and when not to

Introduce one when any of these triggers appears: a **second provider or
model** (routing/fallback/key custody stop being app code), a **second team
or tenant** (fairness, attribution, chargeback), a **budget owner** (someone
must be able to say "stop at \$X/day" and have it enforced), or a **security
review** (PII/guardrails/audit demanded centrally). Equivalently: the first
LLM call is a prototype; the hundredth, from the third team, is a platform
problem. Prefer hosting the layer where you already are if the product
genuinely covers it — APIM/Apigee/Kong AI policies if that is your edge —
and a dedicated gateway (AgentCore Gateway, Azure AI Gateway, LiteLLM,
Cloudflare AI Gateway, Portkey/Prisma AIRS) when it does not, checking
licence/tier gating per feature (Kong AI Rate Limiting Advanced is
Enterprise; LiteLLM per-model budgets are Enterprise; Azure token policies
are not on Consumption).

Do **not** introduce one for a single model, single team, low volume, no
budget owner: the provider SDK plus app-level token/cost logging, provider
quotas and a billing alert cover you, and a gateway adds a hop, a new
single point of failure and on-call surface, added latency on every call,
and a lowest-common-denominator API that can hide provider-specific
features (native prompt caching controls, reasoning parameters, structured
output nuances, streaming details). The honest middle path is a thin
internal client library (one place for keys, logging, retries, cost
attribution) that can be promoted to a gateway when a trigger fires —
design the seam, don't buy the platform early. Interviewers reward naming
what you refuse to build as much as the architecture you draw.

## Failure modes

- **Gateway as SPOF / latency tax:** every model call now depends on gateway
  availability and adds its hop; mitigate with multi-AZ deployment, health
  based routing, timeouts shorter than the caller's deadline, and a tested
  bypass/fallback path — and measure gateway-added latency separately from
  model TTFT.
- **Fallback is not load balancing:** failing over to another provider/model
  changes price, context limit, quality and safety behaviour mid-incident;
  pre-eval the fallback pair, cap its budget separately, and never let a
  fallback silently serve a regulated workload from the wrong region.
- **Budget race / overshoot:** estimate-reconcile plus concurrency means
  caps are soft (framework point 2); reserve worst case, bound in-flight
  reservations per tenant, and alert at 75/90/95% instead of discovering
  the breach on the invoice.
- **Identity collapse:** one shared provider key destroys attribution and
  fairness; virtual keys per team/tenant/feature and real-user identity
  propagation are the fix, with key custody inside the gateway.
- **Semantic-cache wrong answer / tenant leak:** similarity is not
  equivalence; threshold on labelled pairs, scope keys per tenant, TTLs,
  never-cache classes (framework point 5).
- **Guardrail gaps on streams:** input checks are easy, output checks on a
  streamed response are not — at least one vendor documents output
  guardrails not running on streamed requests; specify placement (prompt,
  response, tool call) and streaming behaviour per product.
- **Retry amplification:** gateway retries + app retries + agent retries
  multiply billed input tokens; one retry owner, idempotency keys, and
  retry budgets counted in tokens/dollars, not attempts.
- **Metering after 200:** a streamed `200` is the start of billing, not the
  end; metering, budget reconciliation and abuse detection must run on
  completion/abort, including client disconnects mid-stream.

## Deployment — AWS / GCP / Azure

| Layer | AWS | GCP | Azure |
|---|---|---|---|
| Edge / API gateway | Amazon API Gateway (request throttling/quotas only — not cost control) or ALB + WAF | Apigee (classic Quota/SpikeArrest + AI policies in one product) | Azure API Management (classic policies + AI-gateway capabilities) |
| LLM gateway | Bedrock AgentCore Gateway inference targets (TPM limits, model routing; fallback/guardrail features in Dec 2026 release notes — re-check region/GA), Bedrock quotas + Guardrails at the model layer; or self-host LiteLLM on EKS/ECS | Apigee AI policies (`LLMTokenQuota`, `PromptTokenLimit`, semantic cache via Vertex embeddings + Vector Search, Model Armor sanitisation) in front of Gemini platform models; Agent Gateway token policies early preview — verify before relying | APIM AI capabilities (`llm-token-limit`, semantic cache, `llm-content-safety`, backend pools + circuit breakers; token policies not on Consumption) or dedicated Azure AI Gateway (distinct product, primary path for latest features) in front of Microsoft Foundry models |
| MCP gateway | AgentCore Gateway tool targets + policy | Apigee / Agent Gateway tool governance (verify preview status) | APIM MCP support / Azure AI Gateway tool protection |
| Observability | CloudWatch metrics/logs, OTEL throttle attributes | Apigee AI performance dashboard, Cloud Logging/Monitoring | `llm-emit-token-metric` to Application Insights, Azure Monitor |

Equivalents by layer, not clones: the same product may host two layers
(Apigee, APIM, Kong) or one (AWS API Gateway + AgentCore Gateway). Verify
tier, licence, region and GA/preview per feature before quoting a design;
cloud cost composition is
[0471](0471-ai-cost-architecture-per-cloud-token-gpu-gateway-and-egress-economics.html)
and per-cloud gateway comparison is
[0437](0437-api-gateways-per-cloud-api-gateway-vs-apigee-api-gateway-vs-apim.html).

## Interview follow-ups

- "Request graph flat, LLM bill doubled — diagnose." (Worked example:
  token/cost distribution by feature/tenant/model, input vs output, context
  growth, retries, cache; ~3.4% heavy tail at 40× tokens doubles the bill.)
- "We already have an API gateway — why a second gateway?" (Unit of control;
  then the blurring correction: maybe your API gateway *is* the LLM gateway
  if it is Kong/APIM/Apigee with AI policies — but not AWS API Gateway.)
- "Token quota or dollar budget?" (Both, different masters; 10M tokens can
  be \$30 or \$150.)
- "Can you hard-cap spend?" (Estimate/reserve/reconcile; bounded overshoot
  under concurrency; degrade-vs-block policy at exhaustion.)
- "Semantic cache will cut cost 40%?" (Not universal, product-dependent,
  false-hit budget, tenant scope, never-cache classes; hit-rate claims are
  workload claims until measured on your logs.)
- "Where does the MCP gateway go?" (Branch beside the LLM gateway, loop via
  tool results into context; authority and side effects, not tokens.)
- "Single provider, one team — build it?" (No: SDK + logging + provider
  quotas + billing alert; name the triggers that would change the answer.)

## Cheat sheet

- API gateway counts **requests**; LLM gateway counts **tokens and
  dollars**; MCP gateway controls **tool calls and authority**.
- Flat requests ≠ flat bill: $C = (T_{in} p_{in} + T_{out} p_{out})/10^6$,
  output unknown at admission → estimate, reserve, reconcile, bounded
  overshoot.
- Token quota ≠ dollar budget; enforce both, for capacity/fairness and for
  spend respectively.
- Boundary blurred: Kong/APIM/Apigee host token policies inside the API
  gateway; AWS classic API Gateway does not — AgentCore Gateway is the AWS
  LLM layer. Dedicated Azure AI Gateway ≠ APIM AI capabilities.
- Semantic cache is product-specific (absent/exact-only in Cloudflare and
  Helicone as checked) and can answer wrongly; scope, threshold, TTL,
  never-cache classes.
- Introduce on second provider/team, budget owner or security review;
  refuse it for single-model/single-team/low-volume and say why.

## Primary sources

- Seed (framing only, author claims unverified): Priyanka Todkar, API
  gateway vs LLM gateway — https://lnkd.in/p/dkjQfpkG
- Kong AI Gateway and AI Rate Limiting Advanced (token/cost strategy,
  Enterprise): https://developer.konghq.com/ai-gateway/ ;
  https://developer.konghq.com/plugins/ai-rate-limiting-advanced/ ;
  https://developer.konghq.com/ai-gateway/model-cost-management/
- AWS API Gateway usage plans (request throttling/quotas; not cost
  control): https://docs.aws.amazon.com/apigateway/latest/developerguide/api-gateway-create-usage-plans.html
- Amazon Bedrock AgentCore Gateway inference targets and token rate limits:
  https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-targets-inference.html ;
  https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-rate-limits-enforcement.html ;
  https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/release-notes.html
- Azure AI Gateway vs APIM AI capabilities; APIM token-limit and
  semantic-cache policies:
  https://learn.microsoft.com/en-us/azure/ai-gateway/compare-api-management-service ;
  https://learn.microsoft.com/lt-lt/azure/api-management/llm-token-limit-policy ;
  https://learn.microsoft.com/en-us/azure/api-management/llm-semantic-cache-lookup-policy
- Google Apigee AI token policies and policy reference:
  https://cloud.google.com/apigee/docs/api-platform/tutorials/using-ai-token-policies ;
  https://cloud.google.com/apigee/docs/api-platform/reference/policies
- Cloudflare AI Gateway features (exact-match cache, request rate limiting,
  spend policies): https://developers.cloudflare.com/ai-gateway/features/
- LiteLLM proxy architecture, budgets and caching:
  https://docs.litellm.ai/docs/proxy/architecture ;
  https://docs.litellm.ai/docs/proxy/budgets ;
  https://docs.litellm.ai/docs/proxy/caching
- Portkey (now Prisma AIRS AI Gateway) docs:
  https://portkey.ai/docs/aigw/integrations/libraries/openai-compatible
- Helicone gateway, caching and status:
  https://docs.helicone.ai/gateway/overview ;
  https://docs.helicone.ai/features/advanced-usage/caching ;
  https://us.helicone.ai/signin
