---
title: Workflow/orchestration per cloud: Step Functions vs Workflows/Cloud Composer vs Logic Apps/Durable Functions
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 445
---
# Workflow/orchestration per cloud: Step Functions vs Workflows/Cloud Composer vs Logic Apps/Durable Functions

> 18.3 Data, messaging & edge per cloud · Priority P1

## Definition

Workflow orchestration per cloud — Step Functions (AWS), Workflows + Cloud Composer/Airflow (GCP), Logic Apps + Durable Functions (Azure) — coordinates multi-step processes with state, retries, branching, human approvals and long waits, without hand-rolling state machines in application code.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   Step Functions vs Workflows/Cloud    |
           |     Composer vs Logic Apps/Durable     |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Any process that spans services and time — order fulfilment, document approval, data pipelines, agent tool chains — needs durable state and failure handling per step. Orchestrators provide that state machine as a managed service; the alternative is a database table, a poller and a growing pile of edge cases.

## How it works

- **Step Functions**: state machines in Amazon States Language (JSON) or CDK; Standard workflows (exactly-once state transitions, up to 1 year, priced per state transition) vs Express (high-volume, at-least-once, 5 minutes, priced per request/duration). Native service integrations (Lambda, ECS, SQS, DynamoDB, Bedrock, EMR) reduce glue code; Map state for fan-out (Distributed Map for huge S3 datasets); error handling with retry/catch per state; human approval via task tokens.
- **GCP Workflows**: YAML/JSON definitions calling HTTP/gRPC services and Google APIs, connectors for GCP services, callbacks for human/external events, priced per step. Cloud Composer is managed Airflow for data pipelines — DAGs in Python, scheduling, backfills, rich operator ecosystem; the right tool when the workflow is a data pipeline with lineage and SLAs.
- **Azure**: Logic Apps (low-code designer, 1,000+ connectors, Consumption per-action pricing vs Standard single-tenant with VNet integration) for integration scenarios; Durable Functions for code-first orchestration (chaining, fan-out/in, async HTTP APIs, human interaction, entity state) inside the Functions runtime.

Orchestration vs choreography: central orchestrator gives visibility, compensation logic and audit in one place, at the cost of coupling steps to the workflow definition; event choreography decouples services but makes end-to-end state hard to query. Saga pattern: each step has a compensating action; orchestrator runs compensations in reverse on failure — compensations must be idempotent and designed with the business (refund, release reservation), not just technical rollback.

```
workflow_cost ≈ steps × transitions × per_transition_price   (Standard SF / Logic Apps consumption)
design rule: coarse steps (seconds–minutes of work), not per-record loops in the orchestrator
idempotency_key per step execution → safe retries after timeouts
```

Long waits (days for approval) must not hold compute: orchestrators park state cheaply; timers and callbacks resume execution. Versioning: in-flight executions finish on the old definition (Step Functions) or need explicit migration handling — plan for workflows that outlive deployments.

Cost and limits shape orchestrator choice at volume: per-transition pricing punishes chatty designs, payload size limits force reference-passing, and execution history retention bounds audit design — export history to the log platform rather than relying on console retention. For data pipelines, lineage and backfill semantics (Airflow/Composer, Dagster-style asset models) matter more than raw step execution. Whatever the engine, workflow definitions belong in version control with code review and staging execution against mocked downstreams; a workflow edited only in a console is an undocumented production process with a single point of knowledge failure.

## Worked example

Hypothetical loan application: document upload → OCR/extraction → credit check → fraud screen → human underwriter approval → offer generation → e-signature → disbursement. Orchestrator state machine with parallel credit/fraud branches, retry policies per external API (exponential backoff, circuit-break after N failures), human task with 48-hour SLA timer and escalation, compensation on rejection (release reserved funds, notify applicant). Audit requirement: every state transition logged with actor and inputs hash. Volume 20k applications/day × ~25 transitions = 500k transitions/day — Standard workflow pricing is trivial against loan value; Express would be wrong (duration, exactly-once state semantics). Metrics: cycle time per stage, approval queue age, compensation rate.

## Comparisons & trade-offs

| Dimension | Step Functions | Workflows / Composer | Logic Apps / Durable Functions |
|---|---|---|---|
| Style | State machine JSON/CDK | YAML steps / Airflow DAGs | Low-code designer / code-first |
| Best fit | AWS service orchestration, sagas | API orchestration / data pipelines | Enterprise integration / in-code workflows |
| Human approval | Task tokens | Callbacks | Approvals connectors / external events |
| Pricing | Per transition (Standard) | Per step; Composer environments | Per action; Functions consumption |
| Max duration | 1 year (Standard) | 1 year | Long-running supported |

## Failure modes & traps

Per-record loops exploding transition costs; non-idempotent steps retried into duplicate payments; compensations designed after go-live; workflow definitions as untestable JSON edited in consoles (use CDK/Terraform and local testing); state payload limits (256 KB Step Functions) stuffed with documents instead of references; no dead-letter/alerting on failed executions; human tasks without SLA escalation rotting in queues.

## Interview follow-ups

**Q: Orchestrator vs queue + workers?** A: Queue for independent tasks; orchestrator when steps have dependencies, branching, compensation or audit requirements.

**Q: Airflow vs Step Functions for pipelines?** A: Airflow/Composer for scheduled data pipelines with backfill/lineage; Step Functions for event-driven, AWS-native process orchestration.

**Q: Exactly-once step execution?** A: Orchestrator guarantees state transitions; side effects need idempotency keys and dedupe in downstream services.

**Q: Testing workflows?** A: Unit-test step functions, mock service integrations (Step Functions local / test state API), contract-test compensations, chaos-test timeouts.

**Q: Agent tool chains as workflows?** A: Deterministic workflow shell with model-driven steps inside bounded states — approval and audit points stay in the orchestrator, not the prompt.

## Cheat sheet

- Step Functions (Standard vs Express), Workflows/Composer, Logic Apps/Durable Functions.
- Saga compensations are business actions; design them first.
- Coarse steps, idempotency keys, payload references not documents.
- Human tasks need timers and escalation; parked state is cheap.
- Definitions as code, versioned, with in-flight execution strategy.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
