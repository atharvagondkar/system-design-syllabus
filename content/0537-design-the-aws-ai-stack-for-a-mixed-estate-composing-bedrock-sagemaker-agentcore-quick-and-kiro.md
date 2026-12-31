---
title: 'Design the AWS AI stack for a mixed estate: composing Bedrock, SageMaker, AgentCore, Quick and Kiro without layer confusion (AWS/GCP/Azure)'
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 537
---
# Design the AWS AI stack for a mixed estate: composing Bedrock, SageMaker, AgentCore, Quick and Kiro without layer confusion (AWS/GCP/Azure)

> Cloud AI architecture · System Design

## Definition

A **mixed estate** is one organisation that simultaneously needs a customer-facing AI product, a custom model it trains itself, production agents that act on its systems, an employee-facing analytics surface, and a developer coding environment. On AWS those five jobs map to five different layers, not five substitutes: **Amazon Bedrock** is managed foundation-model access through one API (with Knowledge Bases for managed RAG and Guardrails for configurable safeguards); **Amazon SageMaker AI** is the build-your-own-model layer (train, fine-tune, register, deploy, with HyperPod for large-scale training); **Amazon Bedrock AgentCore** is the production agent runtime layer (13 modular services at the time of writing, including Runtime, Memory, Identity, Gateway, Policy, Observability and Evaluations); **AWS Quick** is the ready-to-use employee surface (Quick Sight BI, Research, Flows, Automate, Index); and **Kiro** is the spec-driven agentic development environment for developers. The design skill is composition: assigning each workload to its layer, wiring identity, data and cost controls across the seams, and refusing to buy one layer to do another layer's job. Bedrock-versus-AgentCore basics, hyperscaler comparison and agent-runtime choice are already covered in [AI platforms compared](0465-ai-platforms-compared-amazon-bedrock-agentcore-vs-gemini-enterprise-agent-platfo.html), [Managed model API vs self-hosted vLLM](0466-managed-model-api-vs-self-hosted-vllm-on-gpu-node-pools-per-cloud.html) and [Agent runtime choices per cloud](0467-agent-runtime-choices-per-cloud-agentcore-runtime-harness-vs-agent-runtime-vs-fo.html); this page is only about selection and composition *inside* AWS. See also [Cloud service-mapping fluency](0423-cloud-service-mapping-fluency-aws-gcp-azure-equivalents-table.html) and [Choosing a cloud](0430-choosing-a-cloud-workload-data-gravity-team-commercial-factors.html). Companion treatments: [Choosing inside AWS for AI PMs](https://atharvagondkar.github.io/ai-pm-syllabus/0527-choosing-inside-aws-bedrock-vs-sagemaker-ai-vs-agentcore-vs-aws-quick-vs-kiro-layer-user-and-composition.html) and [AWS AI service selection in code](https://atharvagondkar.github.io/ai-engineering-syllabus/0558-aws-ai-service-selection-in-code-bedrock-sagemaker-agentcore-quick-and-kiro-boundaries-composition.html).

> Naming and lifecycle note (verified against AWS primary sources, Dec 2026): the employee surface was renamed QuickSight → Amazon Quick Suite (2025-10-09) → Amazon Quick → **AWS Quick** (2026-11-09), with BI continuing as AWS Quick Sight; Amazon Q Business closed to new customers 2026-07-31 with Quick as its successor. Kiro succeeds the Amazon Q Developer IDE plugins (new sign-ups ended 2026-05-15, end of support 2027-04-30); Q Developer in the console became the AWS assistant. The original SageMaker was renamed **SageMaker AI** on 2024-12-03 when "Amazon SageMaker" was reused for the next-generation unified data/analytics/AI platform. Amazon Bedrock Agents ("Agents Classic"), SageMaker Model Monitor, Clarify and Debugger closed to new customers from 2026-07-30 — new agent work goes to AgentCore, and Model Monitor is not a default MLOps step for new teams. Even AWS's own decision guide still says "Amazon Quick Suite" in places; teach the current name with the former names attached.

## Intuition

Think of the estate as a building with five floors that share plumbing. Quick and Kiro are the furnished rooms people walk into — employees ask questions of data, developers turn specs into code — and nobody chooses a model there. Bedrock is the utility supply: metered model intelligence, pay per use, no idle cost. AgentCore is the operating floor where agents run with identity, memory, tool access and audit. SageMaker AI is the workshop where you manufacture a model of your own when the catalogue cannot do the job. Layer confusion is buying a furnished room and trying to run a factory in it (building a customer product inside the employee BI surface), or building a workshop to make something the utility already supplies (training a custom model where a catalogue model plus RAG suffices). AWS's own decision guide layers it the same way: ready-to-use assistants, then build apps/agents, then host/customise/train yourself, in increasing order of operational ownership. Start at the most managed layer that satisfies the requirement; move down only when a named requirement — model control, latency, residency, traffic shape, unit cost at volume — forces it, and decide per workload, not per company.

## How it works / Formal framework

- **Assign by job and user first, service second.** Customer product needing model intelligence → Bedrock. Custom model with your data, features and serving shape → SageMaker AI. Agent that must act, remember, and be governed in production → AgentCore (calling Bedrock models, SageMaker endpoints, or external models). Employee asking questions of business data → AWS Quick. Developer shipping code → Kiro. If two layers seem to fit, the tie-breaker is who the user is and who operates the result.
- **Compose, do not choose once.** The canonical hybrid: a Bedrock catalogue model orchestrates, a SageMaker-hosted specialist model (for example a fine-tuned fraud or reranking model) executes the narrow high-volume step, AgentCore Runtime hosts the agent with Identity, Gateway-mediated tools and Policy, Quick serves employees over the same governed data, and Kiro is where the team builds and maintains all of it. Each layer's output is another layer's input; the seams are APIs, identity and data contracts.
- **Fine-tuning is a boundary, not a wall.** Bedrock offers model customisation and Custom Model Import; SageMaker AI is the deeper-control path (custom training code, feature pipelines, endpoint shapes, HyperPod scale). The selection question is how much of the training/serving stack you must own, not "tune or not".
- **Identity is per layer and must compose.** Employees in Quick, developers in Kiro, the agent's own identity in AgentCore Identity (IdP-compatible: Cognito, Okta, Entra ID, Auth0), tool access mediated by AgentCore Gateway with Policy rules, model access under IAM, training data under SageMaker execution roles. Design the delegation chain explicitly: an agent acting for a user must carry an attenuated, auditable subset of that user's authority, never the service's full authority.
- **Data gravity decides placement.** Knowledge Bases ground Bedrock models in company data; Quick Index/Spaces ground employee questions; SageMaker training consumes feature/label data. Keep each layer in the Region and account boundary where its data already lives, use private networking (VPC/PrivateLink) for the seams, and treat cross-layer data copies as governed products with retention and deletion semantics, not conveniences.
- **Cost architecture is five meters, not one.** Bedrock is per-token/request on demand (provisioned throughput converts it to a fixed floor); SageMaker endpoints bill instance-hours whether or not traffic arrives; AgentCore meters runtime/memory/tool use per session; Quick and Kiro are seat/subscription surfaces. A design that cannot state which meter each workload runs on cannot forecast unit cost.
- **Failure isolation follows layer boundaries.** A Quick outage must not take down the customer agent; a SageMaker endpoint failure should degrade the agent to the catalogue model, not to silence; AgentCore Policy/Gateway failure fails closed for irreversible tools and open-with-alarm only for provably trivial ones. Blast radius is a layering property: mis-bought layers share fate with the wrong neighbours.

$$ \text{ownership} : \text{Quick / Kiro} < \text{Bedrock} < \text{AgentCore} < \text{SageMaker AI} < \text{HyperPod / self-managed} $$

$$ C_{\text{estate}} = C_{\text{tokens}} + C_{\text{endpoint-hours}} + C_{\text{agent-sessions}} + C_{\text{seats}} + C_{\text{seams}} \qquad \text{unit cost} = \frac{C_{\text{estate}}}{N_{\text{successful outcomes}}} $$

The seams term — integration, identity federation, data copies, dual observability — is where mixed estates actually spend; it grows with every layer added without a workload that needs it, which is the quantitative argument against buying all five on day one.

## Diagram

```text
Employees --questions--> AWS Quick (Sight / Research / Flows) --governed data--+
Developers --specs-----> Kiro (IDE / CLI, spec-driven) --------code / IaC------+ 
                                                                                v
Customers --requests--> AgentCore (Runtime / Identity / Gateway / Policy) -> tools and APIs
                             | model calls                    | specialist calls
                             v                                v
                        Amazon Bedrock                  SageMaker AI endpoints
                        (catalogue models,              (custom trained models,
                         Knowledge Bases, Guardrails)    registry, HyperPod training)
Shared plumbing: IAM + IdP delegation, VPC / PrivateLink, KMS, audit logs, cost tags per layer
```

## Worked example

Hypothetical (illustrative numbers only): a retail bank standardised on AWS needs (1) a customer support agent, (2) a custom fraud model, (3) an employee analytics copilot, and (4) faster developer delivery. Composition: the support agent runs on AgentCore Runtime with Identity tied to the bank's IdP, Gateway exposing account APIs as MCP tools under Policy rules (read-only by default, payment actions require step-up approval), calling a Bedrock catalogue model grounded by a Knowledge Base over product documents with Guardrails on inputs and outputs. The fraud model is trained in SageMaker AI on labelled transaction features and served from a SageMaker endpoint; the agent calls it as one tool among many, and a catalogue-model fallback covers endpoint outages. Employees use AWS Quick over governed warehouse data instead of the bank building a BI copilot on Bedrock — the build-your-own analytics platform design in [Design a multi-tenant natural-language analytics platform](0514-design-a-multi-tenant-natural-language-analytics-bi-copilot-platform.html) is what you do only when Quick's surface cannot meet a named requirement. Developers use Kiro's spec-driven workflow for the agent and IaC code, which is a delivery choice, not a runtime dependency: nothing in production calls Kiro. Cost sketch: support volume 1.2M sessions/year averaging 6,000 tokens at a blended USD 4 per million tokens gives token cost near USD 28.8k/year; the fraud endpoint at USD 1.90/instance-hour across 2 instances is about USD 33k/year fixed regardless of volume — the endpoint meter, not tokens, dominates, so utilisation and autoscaling of that endpoint is the first cost lever. Quick/Kiro seats are a known subscription line. What the bank refuses to build: its own agent runtime (AgentCore covers it), its own employee BI surface (Quick covers it), and a custom support LLM (catalogue plus RAG covers it). Each refusal is recorded with the requirement that would reopen it.

## Failure modes

- **Employee surface as customer product:** building the customer-facing agent inside Quick/BI tooling — wrong identity model, wrong scaling and audit shape, and an exit that means rebuilding. Quick is for employees; customers get Bedrock plus AgentCore.
- **Custom training where catalogue plus RAG wins:** months of SageMaker work to match a catalogue model, plus endpoint-hours forever. Require an eval gap, a latency/cost-at-volume case, or a control requirement before training.
- **Agent runtime where a copilot was the job:** deploying AgentCore machinery for employees asking dashboard questions. If nobody's systems are being acted on, Quick is the layer.
- **Partial AgentCore taught as complete:** the common seven-service list (Runtime, Memory, Identity, Gateway, Policy, Observability, Evaluations) omits Harness, Code Interpreter, Browser, Payments, Optimization and Registry. Design against the current 13-service list and label preview/Region limits.
- **Stale-name architecture:** diagrams citing QuickSight-as-standalone, "Amazon Q" as a current product, Agents Classic for new agents, or Model Monitor as a default step for a new team. Names carry lifecycle; date-stamp the diagram.
- **Regulated-data shortcut:** "sensitive data means SageMaker, not Bedrock" is false as stated — Bedrock is used in regulated settings with Guardrails, residency and network controls. The selector is control requirements, not data sensitivity alone.
- **Five meters, one budget line:** token spend forecast while endpoint-hours, agent sessions and seats surprise finance. Tag cost per layer and per workload from day one.
- **Identity collapse at the seams:** the agent calls tools with a broad service role because per-user delegation was hard. Every layer boundary is an authority boundary; attenuate and audit.

## Decision table

| Situation | Design call | Why |
|---|---|---|
| Customer product, catalogue model quality suffices | Bedrock (+ Knowledge Bases, Guardrails) | Most managed; per-token meter; no idle cost |
| Agent must act on systems with audit | Add AgentCore Runtime/Identity/Gateway/Policy | Runtime, delegation and tool governance are the product |
| Narrow high-volume step, eval gap vs catalogue | SageMaker AI specialist endpoint, called as a tool | Pay endpoint-hours only where control/volume justifies |
| Employees questioning business data | AWS Quick, not a built BI copilot | Seat surface over governed data; refuse the build |
| Developer velocity / spec discipline | Kiro; keep it out of the runtime path | Delivery layer, not a production dependency |
| Fine-tuning needed, standard formats | Try Bedrock customisation / Custom Model Import first | SageMaker is deeper control, not the only tune path |
| Steady very high token volume | Price provisioned throughput / SageMaker hosting vs on-demand | Fixed floor wins only above a utilisation threshold |
| New agent work in 2026+ | AgentCore, never Agents Classic | Classic closed to new customers 2026-07-30 |

## Deployment — AWS / GCP / Azure mapping

Nearest equivalents by layer, not one-to-one clones; verify current names and Regional availability before committing, because this market renames and repackages frequently.

| Layer (job) | AWS | GCP | Azure |
|---|---|---|---|
| Ready employee surface | AWS Quick (Sight, Research, Flows, Automate, Index) | Gemini Enterprise / Looker + BigQuery conversational analytics | Microsoft 365 Copilot + Power BI / Fabric |
| Developer coding surface | Kiro (spec-driven IDE/CLI) | Muse / Antigravity-style agentic IDE | GitHub Copilot (agent mode) |
| Managed model access | Amazon Bedrock (Knowledge Bases, Guardrails) | Gemini Enterprise Agent Platform model catalogue (formerly Vertex AI) | Microsoft Foundry models |
| Production agent runtime | Bedrock AgentCore (13 modular services) | Agent Runtime (formerly Vertex AI Agent Engine) + Agent Gateway | Foundry Agent Service |
| Build-your-own models | SageMaker AI (+ HyperPod, Trainium/Inferentia) | Vertex AI training / custom training + endpoints | Azure Machine Learning |
| Identity / network seams | IAM + Identity Center, VPC, PrivateLink | Cloud IAM, VPC Service Controls | Entra ID + Azure RBAC, VNet, Private Link |

On GCP or Azure the same composition logic applies with that cloud's layers; the trap catalogue (employee surface as product, training where catalogue wins, runtime where copilot suffices) is cloud-independent. Multi-cloud estates should still pick one primary agent runtime and identity system per workload — see [Case: design a multi-cloud AI platform](0464-case-design-a-multi-cloud-ai-platform-with-per-cloud-model-access.html).

## Interview follow-ups

**Q: Bedrock, SageMaker, AgentCore, Quick, Kiro — which one do you pick?** A: None singly; they are layers for different users. Assign per workload: Quick/Kiro ready surfaces, Bedrock model access, AgentCore agent runtime, SageMaker custom models, then design the seams.

**Q: When does SageMaker beat Bedrock?** A: When a named requirement forces ownership — eval gap on your data, endpoint shape/latency, cost at steady volume, training control. Not for fine-tuning alone, since Bedrock also customises and imports models.

**Q: What breaks if the customer agent is built in the employee BI surface?** A: Identity, scaling, audit and exit all have the wrong shape; you inherit a seat product's limits for a customer product's obligations.

**Q: How do you cost the estate?** A: Five meters — tokens, endpoint-hours, agent sessions, seats, seams — divided by successful outcomes; the fixed endpoint floor is usually the first surprise.

**Q: What is stale in a 2025 AWS AI diagram?** A: QuickSight/Quick Suite names, Amazon Q as current, Agents Classic for new agents, Model Monitor as a default for new teams, and a seven-service AgentCore list.

## Cheat sheet

- Quick = employees, Kiro = developers, Bedrock = models, AgentCore = agents in production, SageMaker AI = your own models.
- Start most-managed; move down the ownership ladder only on a named requirement; decide per workload.
- Compose: Bedrock orchestrates, SageMaker specialist executes, AgentCore governs, Quick/Kiro never sit in the customer runtime path.
- Five cost meters; tag per layer; endpoint-hours are the fixed floor.
- Current names: AWS Quick, SageMaker AI, AgentCore (13 services); Q Business/Q Developer IDE/Agents Classic/Model Monitor are closed-to-new history.

## Primary sources

- AWS Decision Guide, Choosing a generative AI service (updated 2026-11-14): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/genai-guide.html
- AWS Quick rename (2026-11-09): https://aws.amazon.com/about-aws/whats-new/2026/11/amazon-quick-aws-quick
- What is AWS Quick: https://docs.aws.amazon.com/quick/latest/userguide/what-is.html
- Amazon Q Business availability change: https://docs.aws.amazon.com/amazonq/latest/qbusiness-ug/qbusiness-availability-change.html
- Kiro documentation overview: https://aws.amazon.com/documentation-overview/kiro
- Amazon Q Developer IDE end of support: https://docs.aws.amazon.com/amazonq/latest/qdeveloper-ug/q-developer-ide-end-of-support.html
- Amazon Bedrock AgentCore overview (13 services): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
- Next generation of Amazon SageMaker (SageMaker AI rename): https://aws.amazon.com/blogs/aws/introducing-the-next-generation-of-amazon-sagemaker-the-center-for-all-your-data-analytics-and-ai/
- SageMaker AI features and lifecycle: https://aws.amazon.com/sagemaker/ai/features
- Seed post that triggered this sweep (Alok Sharan, 2026-12-29; four-layer framing, book promotion in the original — framing only, nothing copied): https://lnkd.in/p/d7WCzmpH
