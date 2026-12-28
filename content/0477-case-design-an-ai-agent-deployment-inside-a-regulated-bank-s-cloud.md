---
title: Case: design an AI agent deployment inside a regulated bank's cloud
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 477
---

## Definition

**Prompt:** Design an AI agent deployment for a regulated bank. The agent helps operations staff investigate payment exceptions: it reads case data, queries internal systems, drafts explanations, and proposes actions such as releasing or returning a payment. **Objective:** cut investigation time while keeping every state-changing action human-approved, fully audited, and inside the bank's cloud boundary. **Constraints:** deployment in the bank's AWS account and region; no customer data leaves the VPC; model access via private endpoints only; regulators may inspect decision trails; staff authenticate with bank identity; the agent must never move money autonomously.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | design an AI agent deployment inside a |
           |         regulated bank's cloud         |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Clarifying questions

- Which actions are read-only versus state-changing, and what approval thresholds apply by amount?
- What data classes appear in cases, and what retention applies to prompts, traces, and drafts?
- Which internal systems expose APIs, and what are their rate limits and authorisation models?
- What latency and availability targets apply during payment cut-off windows?
- Which model providers are approved, and is a second model required for resilience?

## Structure

Deploy inside the bank's account: agent runtime containers in private subnets, model access through a Bedrock VPC endpoint, tools behind an internal MCP gateway, and all state in bank-owned stores. The agent loop separates proposal from execution: the model can call read-only tools freely within policy, but any state-changing tool call is converted into a pending action record requiring human approval in the operations console. Identity is delegated: the agent acts with the staff member's scoped authority, never a broad service account. Every step, prompt version, model version, tool call, retrieved document, approval, is written to an immutable audit log the bank owns.

## Quantified model solution

Hypothetical volumes: 8,000 exception cases per day, peak 3 cases per second during cut-off. Each investigation averages 6 model calls, 25k input tokens total with caching, and 8 tool calls. Daily model usage is about 200M input tokens before cache discounts, which sizes provisioned throughput and quota requests. Agent concurrency by Little's law: 3 cases per second arriving, mean investigation 4 minutes including human wait excluded from compute, about 90 seconds of active agent time, so roughly 270 concurrent active sessions; runtime and tool-connection limits are sized to 500 with headroom.

Safety architecture: read tools enforce row-level authorisation against the staff member's entitlements; write tools exist only as proposal endpoints. Approval UI shows the proposed action, amount, evidence links, and the agent's reasoning summary; approver must differ from requester above a threshold amount, enforcing four-eyes principle. Guardrails filter PII in drafts, validate tool arguments against schema and amount caps, and block prompt-injection patterns from case documents, which are treated as untrusted data, never instructions. Evals run on a golden set of historical cases with known outcomes; quality gates block prompt or model changes that drop accuracy or increase unsafe proposals. Degraded mode: if the model endpoint fails, cases route to manual queues with no data loss, because case state lives outside the agent.

## Alternates: when each wins

**Alternate A, vendor SaaS with data masking:** faster to adopt, but case data and prompts leave the bank boundary; wins only if regulators and the bank's risk function accept masked processing, which the constraints here exclude.

**Alternate B, fully self-hosted open-weight model in the VPC:** maximum data control and no external model dependency; wins if model quality on the eval set matches managed models and the bank accepts GPU fleet operations. Loses on model upgrade cadence and operational burden.

The model solution, managed model via private endpoint inside the bank account, balances quality, control, and operability.

## Scaling

Scale agent containers horizontally; sessions are externalised to a state store so instances are disposable. Tool backends are protected by per-system rate limits and circuit breakers at the gateway, with queueing during cut-off peaks rather than retry storms. Model quota is provisioned for peak with a secondary approved model for overflow. New exception types onboard as new tool sets and eval cases, not new deployments. Multi-region within the bank's approved regions provides resilience, with data residency unchanged.

## AWS / GCP / Azure mapping

AWS as specified: EKS or ECS in private subnets, Bedrock via VPC endpoint, IAM roles per workload, KMS customer-managed keys, CloudTrail plus application audit log to immutable storage. GCP equivalent: GKE private clusters, Gemini via Private Service Connect, VPC Service Controls, Cloud KMS. Azure equivalent: AKS private cluster, Foundry models via Private Link, Entra ID, Azure Policy. In all three, identity federation from the bank IdP, private networking, and customer-held keys are the non-negotiables.

## Traps

- Agent holding a broad service account that can release payments, making the model the effective approver.
- Case documents containing injected instructions treated as trusted prompts.
- Audit log capturing conclusions but not evidence, model version, or approver identity, failing regulatory inspection.
- Prompt and trace retention copied from SaaS defaults, violating bank data policy.
- Approval UI that hides amount or evidence, turning four-eyes into rubber-stamping.
- No degraded mode, so model outage stops payment operations.

## Interview follow-ups

**Q: How do you guarantee the agent never moves money alone?** A: State-changing tools exist only as proposal endpoints; execution requires a human approval record, with four-eyes above thresholds, enforced outside the model.

**Q: Whose authority do tool calls use?** A: The staff member's delegated, scoped credentials via the gateway; read tools enforce their entitlements row by row.

**Q: How do you handle prompt injection in case documents?** A: Documents are untrusted data, delimited and labelled; tool policy and argument validation do not depend on model obedience; injection patterns are filtered and logged.

**Q: What does the regulator inspect?** A: Immutable audit trail with prompt/model versions, evidence retrieved, tool calls, proposal, approver, and outcome for every case.

**Q: Model endpoint down at cut-off: what happens?** A: Cases queue to manual processing, state preserved outside the agent, secondary model if approved; payments operations degrade, never halt.

## Rubric

Strong answers separate proposal from execution, delegate user authority, treat documents as untrusted, size concurrency and quota with numbers, and design audit for inspection. Weak answers rely on prompt instructions for safety or let the agent execute with service credentials.

## 60-90 second closing

The agent lives inside the bank's account, reaches the model through private endpoints, reads through a policy-enforcing gateway with the staff member's own authority, and can only propose state-changing actions for human approval. Every step is audited immutably, evals gate every change, and failure degrades to manual queues. That combination, capability inside the boundary, authority outside the model, is what makes an agent deployable in a regulated bank.

## Primary sources


- AWS Documentation, Amazon Bedrock AgentCore overview (Harness, Runtime, Gateway, MCP/A2A): https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/what-is-bedrock-agentcore.html
- AWS Documentation, Agentic AI Lens guardrails/evaluations (Bedrock Guardrails, AgentCore Evaluations/Observability): https://docs.aws.amazon.com/wellarchitected/latest/agentic-ai-lens/agentsec04-bp01.html
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Google Cloud Documentation, Configure Model Armor on a gateway (Agent Gateway guardrails): https://cloud.google.com/gemini-enterprise-agent-platform/govern/configure-model-armor
- Microsoft Learn, Microsoft Foundry capability reference (models, agents, observability, guardrails): https://learn.microsoft.com/en-us/azure/foundry/concepts/capability-reference
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
- Model Context Protocol, Architecture overview (host/client/server, `server/discover`, deprecations): https://modelcontextprotocol.io/docs/draft/learn/architecture
- Model Context Protocol Blog, The 2026-07-28 Specification (stateless core, MRTR, Tasks extension, CIMD/DCR, deprecations): https://blog.modelcontextprotocol.io/posts/2026-07-28/
- Agent2Agent Protocol Specification (latest released 1.0.0; Agent Card, operations, bindings, task states): https://a2a-protocol.org/dev/specification/
- Agent2Agent Protocol Specification 0.3.0 (legacy method/state names, for migration contrast): https://a2a-protocol.org/v0.3.0/specification/

## Deep dive — derivations, edge cases and decision rules

### Approval capacity, not model speed, sets throughput

The binding resource in this design is human approvers. If cases arrive at rate $\lambda$, fraction $f$ need approval, and one approver completes $\mu$ approvals per hour, required approvers for target utilisation $\rho$ are

$$
c \ge \frac{\lambda f}{\mu \rho},\qquad L_q \approx \frac{\rho}{1-\rho}\cdot\frac{1}{\mu}
$$

as a rough queue-wait approximation per approver pool. Take a second scenario distinct from payment exceptions: trade-finance document checking with $3{,}200$ cases daily concentrated in a $6$-hour window, so $\lambda\approx533$ per hour. If $35\%$ need human approval and an approver handles $14$ cases hourly, offered load is $533\times0.35/14\approx13.3$ Erlangs; staffing for $\rho=0.75$ needs about $18$ approvers, not the $14$ a naive average suggests. Sensitivity: if agent quality improvements cut approval fraction to $20\%$, required approvers fall to about $11$, releasing seven staff for complex work. If instead arrival concentration sharpens so the same daily volume lands in $3$ hours, $\lambda$ doubles and approver need roughly doubles to $36$, while model and tool capacity barely change. Staffing plans derived from daily averages therefore fail exactly at cut-off peaks.

### Audit storage and evidence sizing

Regulatory inspection implies retaining prompts, retrieved evidence, tool calls, proposals, and approvals per case. At $180$ KB of compressed audit record per case and $3{,}200$ cases daily, growth is about $576$ MB daily, roughly $210$ GB yearly before replication. Seven-year retention with three copies approaches $4.4$ TB, inexpensive in object storage but demanding in indexing, legal hold, and retrieval drills. Sensitivity: storing full document images rather than references multiplies record size by $40$, pushing seven-year replicated storage toward $176$ TB and making retention policy a board-level cost decision. Hash-chaining daily audit batches adds negligible bytes while giving tamper evidence that plain immutable storage alone does not prove to an inspector. Model-version pinning matters similarly: replaying a disputed case requires the exact prompt template, model identifier, and tool schema versions, so those artifacts join the retention set.

### Edge cases under regulatory pressure

Approvers rubber-stamp when proposals are usually right; track approval latency and override rates, and inject seeded incorrect proposals in training to measure vigilance. Segregation of duties breaks during staff shortages if the system permits self-approval under pressure; the control must hold technically, not procedurally. Sanctions or watchlist data updates mid-investigation can invalidate earlier tool results, so evidence needs timestamps and re-checks before execution. Model provider deprecation of a pinned version forces revalidation on the golden set before migration, with parallel running for high-value case types. Incident disclosure obligations to the regulator need predefined triggers, because an agent defect affecting many cases is an operational incident, not merely a software bug.

### Control thresholds for go-live

- If approver utilisation at peak exceeds $\rho=0.8$, then add approvers or narrow approval scope by amount before expanding case volume.
- If median approval time falls below $20$ seconds on complex cases, then investigate rubber-stamping and require evidence-view confirmation.
- If override rate drops under $1\%$ while seeded-error detection also falls, then retrain approvers and redesign the proposal interface.
- If audit retrieval for a sampled case exceeds $1$ business day, then fix indexing before regulator inspection finds the gap.
- If a model or prompt change drops golden-set accuracy by more than $2$ points, then block promotion regardless of latency or cost gains.

Capacity planning also covers the gateway and tool backends during the same peak: if each case makes $8$ tool calls, the trade-finance peak implies roughly $4{,}264$ tool calls hourly, and downstream systems with per-minute quotas must be checked against that burst rather than the daily mean. Circuit breakers should queue low-value rechecks before they delay high-value approvals.

### Sources

- [AWS PrivateLink VPC endpoints](https://docs.aws.amazon.com/vpc/latest/privatelink/vpc-endpoints.html)
- [Amazon Bedrock Guardrails](https://docs.aws.amazon.com/bedrock/latest/userguide/guardrails.html)
