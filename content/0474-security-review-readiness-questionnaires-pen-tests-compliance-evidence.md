---
title: Security review readiness: questionnaires, pen tests, compliance evidence
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 474
---

## Definition

Security review readiness is the prepared state in which a vendor can answer enterprise security questionnaires, provide compliance evidence, and withstand penetration testing without improvising. The evidence set typically includes SOC 2 Type II or ISO 27001 reports, penetration test summaries, architecture and data-flow diagrams, subprocessor lists, encryption and key-management details, access-control and SDLC policies, incident-response plans, and data retention/deletion procedures. Readiness is an engineering property: controls that exist, are monitored, and produce evidence as a by-product.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | questionnaires, pen tests, compliance  |
           |                evidence                |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Enterprise security review is a trust shortcut: the customer cannot audit your code, so they audit your evidence. Deals stall not because controls are absent but because answers are inconsistent, evidence is stale, or nobody owns the questionnaire. A team that treats readiness as a maintained system, one source of truth for answers, evidence collected continuously, findings tracked to closure, passes reviews in days. A team that treats each questionnaire as a writing exercise passes in quarters, if at all.

## How it works / Formal theory

Build an evidence library mapped to common frameworks: SOC 2 trust services criteria, ISO 27001 Annex A controls, and questionnaire standards such as SIG and CAIQ. Each control has an owner, an implementation description, and fresh evidence, access reviews, vulnerability scan results, backup restore tests, change logs. Automate collection where possible with compliance platforms or cloud policy tooling, and review quarterly.

Penetration testing cadence: at least annual third-party testing of production and the product surface, plus targeted testing after major architecture changes; findings are triaged by severity with remediation SLAs, for example critical within days, high within weeks, and retest evidence for closure. Responsible disclosure and a security contact complete the picture.

```text
review_cycle_time = evidence_freshness + answer_consistency + owner_availability
finding_risk      = severity x exposure x age_open
readiness_rule    = no answer without evidence; no evidence older than its review period
```

Questionnaire operations: a maintained answer bank with approved wording, legal review for contractual commitments, and escalation paths for questions that would commit the company to controls it does not have. Customer-specific architecture reviews add data-flow walkthroughs for their deployment model, especially forward-deployed or regulated contexts where the customer's own controls form part of the answer.

## Worked example

Hypothetical: a vendor enters a bank's review with SOC 2 Type II current, pen test from four months ago with all critical and high findings closed and retested, data-flow diagrams for both SaaS and customer-VPC deployment, and an answer bank covering 80% of the 300-question SIG questionnaire verbatim. Remaining questions route to named owners within 48 hours. The review completes in three weeks. Contrast a competitor with stronger engineering but a pen test from two years ago, inconsistent answers about data retention between questionnaire and contract, and no owner for follow-ups; their review is still open after a quarter. Evidence discipline, not control count, set the pace.

## Comparisons & trade-offs

| Evidence | Proves | Cadence | Watch out |
|---|---|---|---|
| SOC 2 Type II | Controls operated over a period | Annual observation window | Scope must cover the product sold |
| ISO 27001 | ISMS maturity and control set | Annual surveillance | Certificate scope versus product scope |
| Pen test report | Resistance to realistic attack | Annual + major changes | Summary sharing under NDA; retest closure |
| Cloud posture scans | Configuration hygiene | Continuous | Findings backlog without owners |
| Policies | Intent and accountability | Annual review | Policy without operating evidence |

Frameworks overlap; map controls once and reuse evidence across questionnaires instead of rebuilding per customer.

## Failure modes & traps

- Answering aspirationally: claiming controls that are planned, which becomes a contractual and legal exposure when discovered.
- Stale evidence: last year's pen test or an expired report presented as current.
- Scope mismatch: certification covers the corporate IT estate but not the product being bought.
- Inconsistent answers across questionnaire, contract, and sales calls, which reviewers read as untrustworthiness.
- Pen test findings accepted without remediation plan or compensating controls.
- Subprocessor list incomplete, especially AI model providers and data processors added by engineering without review.

## Interview follow-ups

**Q: What makes a vendor pass security review quickly?** A: Current certifications in scope, fresh pen test with closed findings, consistent evidence-backed answers, and named owners for follow-ups.

**Q: SOC 2 Type I versus Type II?** A: Type I attests control design at a point in time; Type II attests operating effectiveness over a period, which enterprise reviewers weight far more.

**Q: How do you handle a questionnaire item you cannot meet?** A: Answer honestly with compensating controls and a dated roadmap; never claim a control that does not exist.

**Q: Pen test cadence and closure?** A: At least annual third-party, plus after major changes; severity-based remediation SLAs and retest evidence.

**Q: Why do AI vendors get extra scrutiny?** A: Prompt/data retention, model subprocessors, training-use terms, and output risks; evidence must cover the model supply chain explicitly.

## Cheat sheet

- Readiness = controls + fresh evidence + consistent answers + owners.
- SOC 2 Type II and ISO 27001 in product scope; pen test annual with retest.
- Answer bank mapped to SIG/CAIQ; no answer without evidence.
- Honest gaps with compensating controls beat aspirational claims.
- Keep subprocessor list current, including model providers.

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
