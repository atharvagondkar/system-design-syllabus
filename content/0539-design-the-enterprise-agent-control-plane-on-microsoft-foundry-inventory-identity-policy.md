---
title: 'Design the enterprise agent control plane on Microsoft Foundry: inventory, identity, policy, grounding, tool gateway, observability and FinOps (AWS/GCP/Azure)'
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 539
---
# Design the enterprise agent control plane on Microsoft Foundry: inventory, identity, policy, grounding, tool gateway, observability and FinOps (AWS/GCP/Azure)

> Cloud AI architecture · enterprise agent governance as a system-design problem

## Definition

An **enterprise agent control plane** is the layer that knows which agents
exist, who owns them, what identity each one acts with, which models, data
and tools it may reach, what it cost, how it behaved, and how it is stopped —
separate from the **data plane** where any single agent run actually executes.
On the Microsoft estate that control plane is a composition, not one product:
**Microsoft Foundry** (renamed from Azure AI Foundry at Ignite, 18 Nov 2025;
Azure AI Studio before that) is where agents are built and run — Foundry Agent
Service, Foundry models, **Foundry IQ** grounding, **Toolboxes** behind one
MCP endpoint, and the model router — while **Microsoft Foundry governance**
(the surface previously labelled Foundry Control Plane, centred on
Manage > Fleet / Cost / Operations / Compliance in the new portal) is the
developer/platform fleet view. Around it sit **Microsoft Entra Agent ID** for
agent identity, **Azure Policy** for guardrail/egress/tool policy,
**Microsoft Purview** (data audit/DLP) and **Microsoft Defender** (threat
protection) as optional integrations, **Agent 365** as the enterprise-wide
registry/control plane across platforms, **Copilot Studio / Agent Builder**
as the low/no-code employee surface, and **Microsoft 365 Copilot / Teams** as
a publishing destination. The design skill is drawing those boundaries
honestly: which layer enforces, which only observes, which is GA and which is
preview, and what falls outside inventory altogether. Hyperscaler comparison,
runtime choice, gateway identity/policy, RAG deployment and eval wiring are
already covered in
[AI platforms compared](0465-ai-platforms-compared-amazon-bedrock-agentcore-vs-gemini-enterprise-agent-platfo.html),
[Agent runtime choices per cloud](0467-agent-runtime-choices-per-cloud-agentcore-runtime-harness-vs-agent-runtime-vs-fo.html),
[MCP/A2A gateway placement and identity/policy enforcement](0468-mcp-a2a-gateway-placement-and-identity-policy-enforcement-in-cloud.html),
[RAG deployment per cloud](0469-rag-deployment-per-cloud-ingestion-vector-search-grounding-services.html),
[Eval, observability and guardrails wiring per cloud](0470-eval-observability-and-guardrails-wiring-per-cloud-ai-platform.html),
[Cloud service-mapping fluency](0423-cloud-service-mapping-fluency-aws-gcp-azure-equivalents-table.html),
[Harness vs control-tower fleet governance](0506-harness-vs-control-tower-fleet-governance-evidence-chain-and-kill-switches-above-per-run-h.html)
and the mirror composition in
[Design the AWS AI stack for a mixed estate](0537-design-the-aws-ai-stack-for-a-mixed-estate-composing-bedrock-sagemaker-agentcore-quick-and-kiro.html);
this page is only the within-Microsoft control-plane composition.

> Provenance and honesty note: this page was prompted by a LinkedIn post
> framing Microsoft Foundry as the enterprise agent platform (Anurag
> Karuparti, seed link in Primary sources). The author's newsletter-size
> claim ("4k") was not verified from public sources and is treated as an
> author claim; the post's platform-first framing is used as topic framing
> only, nothing copied. Status labels below were checked against Microsoft
> primary documentation in Dec 2026; a few GA dates rest on secondary
> Ignite/Build roundups where Learn pages had not yet surfaced, so re-verify
> GA/preview status, region availability and licensing before committing an
> architecture to any preview surface.

## Intuition

Think of an airport: agents are aircraft, runs are flights, and the control
plane is air-traffic control plus the registry of tail numbers. Foundry is
the airport where most aircraft are built, fuelled (models, grounding, tools)
and flown. Governance/Fleet is the tower's radar — but radar only sees
aircraft with transponders: supported Foundry agent types, a few Azure agent
services, and whatever you manually register. Classic agents, Azure OpenAI
assistants, shadow agents in another cloud, and a team's laptop prototype
are invisible until registered, which is why Agent 365 exists as the
enterprise registry above the developer fleet view. Entra Agent ID gives each
aircraft its own tail number and licence instead of the airline's master key.
Azure Policy is the rulebook — but a rulebook in **Audit** mode only writes
down violations; **Deny** is what stops a non-compliant aircraft leaving the
gate, and even Deny blocks new create/update operations while existing
violations wait for remediation. Guardrails, Purview and Defender are
inspectors with specific jurisdictions, not a blanket force field: each has a
scope, a status (several preview), and a default mode that may be
observe-only. Publishing to Teams/M365 Copilot is opening a public terminal
door — for a private-network project that door is a deliberately scoped
public endpoint, not a detail to discover after launch. The interview-grade
answer never says "every request passes every check"; it names, per layer,
what is enforced, what is audited, what is preview, and what is not covered.

## How it works / Formal framework

**1. Inventory first, and state its blind spots.** Manage > Fleet > Agents
auto-discovers Foundry prompt, workflow and hosted agents, Azure SRE Agent
and Logic Apps agents, plus manually registered custom agents. Classic
agents and Azure OpenAI assistants are not supported; third-party,
other-cloud and shadow agents are not auto-discovered magic — they enter via
registration and, at enterprise scope, Agent 365. Fleet metrics depend on
Application Insights / OpenTelemetry instrumentation and on the viewer's
permissions; fleet cost is an estimate, not a billing record, and
"unavailable" must never be rendered as zero or compliant. Design the
registry contract explicitly: owner, environment, data classification, tool
allow-list, model deployments, identity, cost centre, kill switch — an agent
without an owner is a finding, not a row.

**2. Identity per agent, least privilege by construction.** Entra Agent ID
models an agent as a specialised Entra service principal under a blueprint;
Foundry auto-provisions the blueprint and a default-instance identity, which
starts with **no resource permissions** — RBAC must be granted per downstream
resource, and re-granted/checked when an agent is published. Legacy agents
keep a shared project identity with no in-place upgrade, so migration is a
design item, not a toggle. Conditional Access, ID Protection and access
packages for agents may require Agent 365 licensing. The delegation rule from
[0468](0468-mcp-a2a-gateway-placement-and-identity-policy-enforcement-in-cloud.html)
applies unchanged: an agent acting for a user carries an attenuated,
auditable subset of that user's authority, never the platform's full
authority.

**3. Policy: audit is not deny, and preview is not GA.** Azure Policy can
govern guardrail assignment, tool allow/deny lists, agent kinds and hosted
agent egress — but many built-in definitions are still labelled
**[Preview]**, compliance scans lag, Audit mode only reports, and Deny blocks
new non-compliant create/update while existing violations need remediation
workflows. Agent content-safety guardrails are preview, with four
intervention points (user input, tool call — preview, tool response —
preview, output), and they apply to Foundry Agent Service agents, not to
other agents merely registered in governance; model guardrails cover Foundry
Models sold by Azure with exceptions such as audio transcription. Hosted
agent egress controls are GA (Transform rules preview; Azure Policy
governance of egress preview). Purview integration (audit, DSPM for AI, DLP,
labels, eDiscovery, retention) is optional and scenario/licence/config
dependent — audit visibility is not DLP enforcement. Defender real-time
protection for Foundry agents is preview and audit-mode by default until a
block rule is enabled. Scheduled AI red teaming (PyRIT-based) is real but
narrow: synthetic data, agentic categories cloud-only, single-turn,
English-only, limited regions, preview elements — not a substitute for human
red teaming.

**4. Grounding and tools as governed supply.** Foundry IQ is the knowledge
layer (Azure AI Search was renamed Foundry IQ (Azure AI Search) in Nov 2026;
knowledge bases GA Jun 2026, with some sources/features preview — remote
SharePoint, Fabric Data Agent/Ontology, MCP source, knowledge graphs), sitting
beside Fabric IQ (business data), Work IQ (M365 context) and Web IQ.
Indexed sources (search index, Blob, Azure SQL, OneLake, indexed SharePoint,
files) differ in status from remote/federated ones, so "connects to
SharePoint/SQL/Fabric" is directionally right and architecturally useless
without per-source status, ACL propagation and freshness semantics.
Toolboxes are named, versioned tool bundles behind **one MCP endpoint**
(GA for hosted agents; check agent type for prompt agents), and the Tools
Catalog exposes 1,000+ connectors (1,400+ Logic Apps business connectors as
MCP). The control-plane point: tools are supplied through a versioned,
policy-checked gateway, not pasted into each agent — tool allow/deny,
egress rules and audit attach at that seam.

**5. Model choice: catalogue count is not router pool.** Microsoft markets
11,000+ models in Foundry Models, while Learn training/catalogue material
simultaneously says over 1,900; the larger figure includes Hugging Face /
managed-compute / partner-community long tail. Never imply 11k equally
deployable, governed, region-available, tool-calling models — the
tool-by-model matrix shows many models without tool support. The model
router is GA but routes only across a small curated pool (tens of models,
region/version dependent; some families need prior deployment/enablement).
Teach selection by task eval, cost, latency, residency and tool support, not
by catalogue size.

**6. Observability loop, with humans in it.** OpenTelemetry GenAI traces
flow to Application Insights; evaluations run over datasets, simulations or
existing traces (trace evaluation is preview-marked in places and needs
instrumentation — missing spans degrade everything downstream). **Insights**
(public preview Sep 2026, GA at Ignite 2026 per roundups; needs a GPT-5+
judge deployment and connected App Insights) groups recurring trace
behaviour into findings with evidence and likely cause for human review; it
does not automatically turn traces into evals. **Agent Optimizer** (preview)
compares baseline vs candidate instructions/skills/model/tool descriptions
with a composite score and ranked candidates; a human promotes — it does not
auto-modify production, and tools with side effects can act during
evaluation runs, which is a sandboxing requirement. Human-in-the-loop is
framework-level (Microsoft Agent Framework approvals, LangGraph interrupts,
browser Live View/take-control, Logic Apps), not a single Foundry-wide
guarantee for every agent type and tool; a tool-call guardrail is not a human
approval. Managed memory stores are preview and are not supported in every
harness; session filesystem is not long-term memory.

**7. Publishing boundary and private networking.** Publishing a Foundry agent
to Microsoft 365 Copilot / Teams is GA (Jun 2026): the portal compiles a
Teams app package and submits it to the Copilot/Teams catalogues; shared
scope is immediate, org scope needs M365 admin approval. For
private-network projects, portal publish is unsupported — the REST path with
`enable_m365_public_endpoint` creates a scoped public Activity Protocol
route because M365 requires a public-routable endpoint. That is a deliberate
hole in the private boundary: design its authentication, data-processing and
residency review explicitly, or do not publish. Framework paths also matter
at this boundary: named hosted paths include Microsoft Agent Framework,
LangGraph, OpenAI Agents SDK and Claude Agent SDK, while CrewAI / Semantic
Kernel / custom code use protocol libraries directly and own their
orchestration, tools and memory — "Copilot SDK" is ambiguous and must be
disambiguated (M365 Agents SDK / Teams SDK channel plumbing vs the preview
Copilot harness in Foundry vs GitHub Copilot).

**8. FinOps: visibility now, enforcement preview.** Fleet/Cost views plus
quotas give per-agent cost and token visibility when telemetry is wired, but
**cost controls — dollar/token budgets with alert/block — are preview**, and
fleet cost is estimated. Until enforcement is GA for your agent types, the
honest design pairs preview budgets with hard quotas, per-owner cost tags,
alerting on burn rate, and a manual kill switch whose owner is named.

$$ \text{coverage} = \frac{\text{agents inventoried with owner + identity + telemetry}}{\text{agents actually running (incl. shadow / other-cloud)}} \qquad \text{unavailable} \ne 0 \ne \text{compliant} $$

$$ \text{enforcement} = \text{scope} \times \text{status (GA/preview)} \times \text{mode (audit/deny/block)} \qquad C_{\text{agent}} = C_{\text{tokens}} + C_{\text{hosted sessions}} + C_{\text{tools}} + C_{\text{grounding}} + C_{\text{seats/licences}} $$

If any factor in the enforcement product is zero — wrong scope, preview you
cannot rely on, audit-only mode — the layer observes; it does not control.
Unit cost divides by successful, policy-compliant outcomes, with preview
budget enforcement labelled as such.

## Diagram

```text
Employees --> M365 Copilot / Teams <--publish (GA; admin approval)---+
              Copilot Studio / Agent Builder (low/no-code surface)    |
Customers --> Foundry Agent Service (prompt / workflow / hosted) ------+
                   | models            | grounding          | tools
                   v                   v                    v
              Foundry models      Foundry IQ          Toolboxes (one
              + model router      (indexed/remote)    MCP endpoint)
Control plane: Foundry governance (Fleet / Cost / Operations / Compliance)
               + Agent 365 enterprise registry (cross-platform)
Identity/policy: Entra Agent ID per agent, Azure RBAC, Azure Policy
               (Audit vs Deny), guardrails (preview points), egress
Optional inspectors: Purview (audit/DLP) + Defender (preview, audit-first)
Observability: OTel traces -> App Insights -> evals / Insights / Optimizer
Private network: VNet + private endpoints; M365 publish needs scoped
               public Activity Protocol endpoint (REST path)
```

## Worked example

Hypothetical (illustrative numbers only): a bank standardised on Microsoft
needs (1) a customer-facing servicing agent, (2) an employee copilot in
Teams over policy documents, and (3) a fleet view its risk team can sign.
Composition: the servicing agent is a hosted Foundry agent in a
private-network project — per-session VM-isolated sandbox, dedicated Entra
Agent ID identity granted RBAC only to the account-read APIs it needs,
Toolboxes exposing those APIs as versioned MCP tools under tool allow-list
policy, egress locked to named endpoints, Foundry IQ grounding over indexed
product documents with ACL propagation, model router across the small
curated pool it has actually evaluated. The employee copilot is published to
Teams (GA path, org scope after M365 admin approval); because the project is
private-network, publishing uses the REST path with the scoped public
Activity Protocol endpoint, reviewed as a boundary change — not the portal.
Low/no-code departmental agents live in Copilot Studio, registered into
Agent 365 so the enterprise registry sees them, while Foundry governance
shows the developer fleet; classic agents and assistants found in the estate
are inventoried manually with a migration date, because Fleet will not
discover them. Policy rollout is staged: Azure Policy guardrail/tool/egress
definitions start in Audit for one compliance-scan cycle to size violations,
then Deny for new create/update in production subscriptions, with a
remediation queue for existing violations; Defender real-time protection
runs audit-first (preview) before any block rule; Purview audit is enabled
for the employee copilot's data sources without claiming DLP enforcement
until scenario coverage is verified. FinOps: per-agent cost tags and quotas
now, preview dollar/token budgets alerting at 80% with a named owner holding
the kill switch, because block enforcement is preview. Cost sketch:
2.0M servicing sessions/year at 8,000 tokens and a blended USD 5 per million
tokens is about USD 80k/year in model tokens; hosted-session, grounding and
tool meters plus Agent 365 / M365 licensing are separate lines, and the
fleet dashboard's estimate is reconciled monthly against billing, never
quoted as billing. What the bank refuses to claim: that guardrails cover the
Copilot Studio agents (wrong scope), that Fleet sees everything (classic and
shadow agents), or that budgets block spend (preview).

## Failure modes

- **"Every request passes the guardrails":** false as a universal —
  non-Foundry agents registered in governance, classic agents/assistants
  outside fleet support, preview tool-call/tool-response checks, model
  exceptions, audit-mode defaults. Name scope, status and mode per layer.
- **Audit mistaken for enforcement:** Azure Policy in Audit, Defender
  audit-first, Purview audit without DLP — three dashboards, zero blocks.
  Stage Audit → Deny/block deliberately and remediate existing violations.
- **Inventory theatre:** Fleet green while classic, shadow and other-cloud
  agents run unregistered. Coverage denominator includes what radar cannot
  see; Agent 365 + manual registration close the gap, not hope.
- **Shared identity:** legacy agents on the project identity, or a new agent
  identity granted broad RBAC "temporarily". Per-agent identity starts with
  no permissions — keep it that way, grant per resource, re-check on publish.
- **11k-model architecture:** designing as if the router chooses among
  11,000 governed models. Router pool is tens; catalogue includes
  managed-compute/community long tail; many models lack tool calling.
- **Insights/Optimizer autopilot:** expecting traces to become evals or
  production changes automatically. Findings need human review, candidates
  need human promotion, and evaluation runs can trigger tool side effects.
- **Private-network publish surprise:** discovering at launch that M365
  needs a public-routable endpoint and portal publish is unsupported for
  private projects. Design the scoped public route and its review up front.
- **Preview FinOps as a hard cap:** quoting preview budgets as guaranteed
  spend blocks while fleet cost is an estimate. Pair with quotas, tags,
  burn alerts and a named kill-switch owner.
- **Framework name soup:** CrewAI presented as a first-class adapter, or
  "Copilot SDK" left ambiguous. Named hosted paths vs protocol-library
  custom code changes who owns orchestration, memory and approvals.
- **Red-team checkbox:** scheduled synthetic, single-turn, English-only runs
  presented as adversarial assurance. It is a regression signal, not a human
  red team.

## Decision table

| Situation | Design call | Why |
|---|---|---|
| Developer/platform fleet on Foundry | Foundry governance (Fleet/Cost/Ops/Compliance) | Right scope for prompt/workflow/hosted agents |
| Enterprise-wide registry incl. Copilot Studio, third-party | Add Agent 365 above Foundry governance | Fleet does not auto-discover everything |
| New agent needing downstream access | Entra Agent ID, RBAC per resource, no broad grants | Identity starts empty by design |
| Policy rollout in production | Audit one scan cycle, then Deny + remediation queue | Audit reports; Deny blocks new violations only |
| Tool supply for many agents | Toolboxes: versioned bundle, one MCP endpoint | Policy/audit attach at one seam |
| Grounding over SharePoint/SQL/Fabric | Foundry IQ, per-source status + ACL/freshness check | Indexed vs remote sources differ in GA status |
| Model selection argument | Eval/cost/residency/tool support; ignore 11k headline | Router pool is tens, catalogue is long tail |
| Employee surface in Teams/M365 | Publish GA path; org scope = admin approval | Distribution decision, not a deploy detail |
| Private-network project + M365 publish | REST + scoped public Activity endpoint, reviewed | Portal publish unsupported; boundary change |
| Spend must hard-stop | Quotas + tags + alerts + kill switch; budgets labelled preview | FinOps enforcement is preview, cost is estimated |
| Behaviour regression hunting | OTel → App Insights → evals/Insights, human promotion | No automatic traces-to-evals or auto-deploy |

## Deployment — AWS / GCP / Azure equivalents

Nearest equivalents by control-plane job, not one-to-one clones; verify
current names, GA/preview status, regions and licensing before committing,
because this market renames and repackages frequently.

| Control-plane job | Azure / Microsoft | AWS | GCP |
|---|---|---|---|
| Build/run agents | Foundry Agent Service (prompt/workflow/hosted) | Bedrock AgentCore (Runtime/Harness) | Gemini Enterprise Agent Platform, Agent Runtime |
| Developer fleet governance | Foundry governance (Fleet/Cost/Ops/Compliance) | AgentCore Observability/Registry + AWS Organizations policies | Agent Platform governance + Organization Policy |
| Enterprise agent registry | Agent 365 | AgentCore Registry + Service Catalog / Control Tower | Agent registry / Gemini Enterprise admin |
| Agent identity | Entra Agent ID + Azure RBAC | AgentCore Identity + IAM roles | Agent identity + Cloud IAM |
| Policy (audit vs deny) | Azure Policy (many definitions preview) | SCPs, IAM policies, AgentCore Policy | Organization Policy, IAM deny policies |
| Guardrails | Foundry guardrails (agent points preview) | Bedrock Guardrails, AgentCore Policy | Model Armor / safety filters |
| Grounding | Foundry IQ (ex Azure AI Search) | Bedrock Knowledge Bases | Vertex AI Search / RAG Engine |
| Tool gateway | Toolboxes (one MCP endpoint), Tools Catalog | AgentCore Gateway (MCP) | Agent Gateway / Apigee MCP |
| Model catalogue + router | Foundry Models (11k marketing) + model router (small pool) | Bedrock catalogue + intelligent prompt routing | Model catalogue + routing |
| Employee surface / publish | M365 Copilot, Teams, Copilot Studio | AWS Quick | Gemini Enterprise |
| Data/threat inspectors | Purview, Defender (preview real-time) | Macie/GuardDuty, Verified Access | Sensitive Data Protection, Security Command Center |
| Observability/evals | App Insights, OTel, Insights, Optimizer (preview) | CloudWatch, AgentCore Observability/Evaluations | Cloud Trace/Monitoring, Gen AI evaluation |
| FinOps | Fleet cost (estimate), budgets preview | Cost Explorer, Budgets, per-agent tags | Cloud Billing budgets, labels |

On AWS or GCP the same composition logic applies with that cloud's layers;
the trap catalogue (audit ≠ deny, inventory blind spots, preview enforcement,
catalogue-count marketing, publish-boundary surprises) is cloud-independent.
The mirror composition is
[Design the AWS AI stack for a mixed estate](0537-design-the-aws-ai-stack-for-a-mixed-estate-composing-bedrock-sagemaker-agentcore-quick-and-kiro.html);
multi-cloud estates should still pick one primary registry and identity
system per workload.

## Interview follow-ups

**Q: Foundry governance or Agent 365 — which is the control plane?** A: Both,
at different scopes: Foundry governance is the developer/platform fleet view
for supported Foundry/Azure agents; Agent 365 is the enterprise registry
across platforms including Copilot Studio and third-party agents. Claiming
either alone sees everything is the failure.

**Q: Your guardrails are configured. Are you enforced?** A: Only where scope,
status and mode multiply to non-zero: agent guardrail points are preview,
registered non-Foundry agents are out of scope, Azure Policy Audit only
reports, Defender starts audit-first. Enforcement needs Deny/block modes and
remediation of existing violations.

**Q: How many models can the router choose from?** A: Tens in the curated
router pool, region/version dependent — not the 11,000+ catalogue headline,
which includes managed-compute/community long tail and models without tool
calling.

**Q: The project is private-network. Publish to Teams?** A: Portal publish is
unsupported; use the REST path with a scoped public Activity Protocol
endpoint, org-scope admin approval, and an explicit boundary/data review —
or do not publish.

**Q: Can FinOps hard-cap agent spend?** A: Not yet as a guarantee: fleet cost
is estimated and dollar/token budget alert/block controls are preview. Pair
quotas, cost tags, burn alerts and a named kill-switch owner.

**Q: Insights found a regression. What happens automatically?** A: Nothing
deploys automatically — Insights produces findings for human review, trace
evaluation scores history, Optimizer (preview) ranks candidates, and a human
promotes. Evaluation runs need sandboxing because tools can have side
effects.

## Cheat sheet

- Foundry = build/run; governance/Fleet = developer fleet radar; Agent 365 =
  enterprise registry; Copilot Studio = low/no-code surface; M365/Teams =
  publish destination. Different scopes, not substitutes.
- Inventory has blind spots: classic agents, assistants, shadow/other-cloud
  agents need registration/migration; unavailable ≠ zero ≠ compliant.
- Entra Agent ID per agent, starts with no permissions, RBAC per resource,
  re-check on publish; legacy shared identity has no in-place upgrade.
- Enforcement = scope × GA/preview × audit/deny/block. Audit observes;
  Deny blocks new create/update; existing violations need remediation.
- Guardrails: agent points preview, Foundry Agent Service scope only.
  Purview audit ≠ DLP. Defender real-time preview, audit-first.
- Foundry IQ grounding per-source status; Toolboxes = versioned tools behind
  one MCP endpoint; router pool is tens, catalogue 11k is marketing long tail.
- Insights ≠ automatic evals; Optimizer preview, human promotes; HITL is
  framework-level, not a platform guarantee; memory preview.
- M365 publish GA with admin approval; private-network needs REST + scoped
  public endpoint. FinOps budgets preview, fleet cost estimated — quotas,
  tags, alerts, kill switch until enforcement is GA.

## Primary sources

- Microsoft Foundry governance overview (ex Foundry Control Plane): https://learn.microsoft.com/en-us/azure/foundry/control-plane/overview
- Manage agents / fleet inventory: https://learn.microsoft.com/en-us/azure/foundry/control-plane/how-to-manage-agents
- Guardrails overview: https://learn.microsoft.com/en-us/azure/foundry/guardrails/guardrails-overview
- Guardrail policy quickstart (Audit vs Deny): https://learn.microsoft.com/en-us/azure/ai-foundry/control-plane/quickstart-create-guardrail-policy?view=foundry
- Policy definitions reference: https://learn.microsoft.com/en-us/azure/ai-services/policy-reference
- Hosted agent egress + Azure Policy: https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/govern-hosted-agent-egress-azure-policy
- What is Foundry IQ: https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
- Knowledge sources overview: https://learn.microsoft.com/en-us/azure/search/agentic-knowledge-source-overview
- Toolboxes (hosted agents): https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/use-toolbox-hosted-agent?pivots=python
- Connectors / managed MCP: https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/tools/connectors
- Model router models (curated pool): https://learn.microsoft.com/azure/foundry/openai/concepts/model-router-models
- Foundry Models catalogue (11,000+ marketing count): https://azure.microsoft.com/en-gb/products/ai-foundry/models/
- Agent Optimizer overview (preview): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/agent-optimizer-overview
- Agent Insights: https://learn.microsoft.com/azure/foundry/observability/how-to/agent-insights
- Trace evaluation: https://learn.microsoft.com/en-us/azure/foundry/observability/how-to/cloud-evaluation-deployed-interactions
- Publish to M365 Copilot / Teams: https://learn.microsoft.com/azure/foundry/agents/how-to/publish-copilot
- Publish from a virtual network (private-network path): https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/publish-copilot-virtual-network
- Hosted agents concept: https://learn.microsoft.com/azure/foundry/agents/concepts/hosted-agents
- Migrate hosted-agent preview (framework paths): https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/migrate-hosted-agent-preview
- Agent identity (Entra Agent ID): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/agent-identity
- AI Red Teaming Agent: https://learn.microsoft.com/en-us/azure/foundry/concepts/ai-red-teaming-agent
- Quotas / GA statement: https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/limits-quotas-regions
- Defender real-time protection for AI agents: https://learn.microsoft.com/en-us/defender-xdr/security-for-ai/ai-agent-real-time-protection
- Seed post that triggered this sweep (Anurag Karuparti; platform-first framing, newsletter-size claim unverified — framing only, nothing copied): https://lnkd.in/p/dRkzEWHq
