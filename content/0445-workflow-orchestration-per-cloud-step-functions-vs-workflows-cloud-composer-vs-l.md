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

## Deep dive — derivations, edge cases and decision rules

### Retry budgets and fan-out cost multiplication

Orchestrator retries (Step Functions, Workflows, Logic Apps, Durable Functions) follow exponential backoff, so worst-case time for a step with initial delay $d$, multiplier $m$, and $n$ attempts is

$$T_{worst} = \sum_{i=0}^{n-1} d\,m^{i} + n \times T_{step}, \qquad E[\text{attempts}] = \frac{1}{1-p}$$

for per-attempt failure probability $p$. With $p=0.2$, expected attempts are $1.25$, but the tail matters: $1\%$ of executions need four or more attempts, and those executions dominate support tickets. Fan-out multiplies both cost and failure probability: a Map/parallel branch over $N$ items each succeeding with probability $q$ succeeds entirely with probability $q^N$, so $N=1{,}000$ items at $q=0.999$ gives only $37\%$ clean runs; partial-failure handling is therefore the normal path, not an exception. Per-transition pricing compounds similarly: total transitions equal steps times items times retries, so a design that is cheap for one record becomes a line item at batch scale.

### Second example: insurance claims intake

Suppose a hypothetical insurer processes $8{,}000$ claims/day through a workflow: document classification, parallel checks (coverage, fraud score, repair-network lookup), human adjuster review for $15\%$ of claims, and payment. Each claim averages $18$ state transitions, giving $144{,}000$ transitions/day; at a hypothetical USD 0.025 per thousand transitions that is USD 3.60/day, negligible beside adjuster time. The fan-out is inside classification: claims carry a median of $6$ documents, so document-level steps run $48{,}000$ times/day, and a $1\%$ document-classification failure rate means about $6\%$ of claims have at least one failed document needing a fallback path. Sensitivity: if a storm event multiplies claims tenfold to $80{,}000$/day for a week, transition cost rises to USD 36/day — still trivial — but human review at $15\%$ becomes $12{,}000$ tasks/day against adjuster capacity of $2{,}000$, so the workflow must triage by claim value and auto-approve low-value claims under a threshold, or queue age explodes. The binding constraint is never the orchestrator; it is the scarcest downstream resource the workflow feeds.

### Where orchestration designs rot

Compensations that refund or release reservations fail themselves, leaving sagas stuck mid-rollback without an operator queue. Workflow definitions versioned in place strand long-running executions on semantics nobody remembers. Payload limits push teams to pass documents through state, hitting size caps only for the largest, most important cases. Timers for human tasks fire during weekends and escalate to empty queues. Callback tokens leaked into logs let anyone resume an approval step. Express/high-volume modes with at-least-once semantics quietly duplicate side effects that Standard mode would have prevented.

### Decision rules

- If $q^N$ for a fan-out falls under $0.9$, then design partial-success reconciliation as the primary path before launch.
- If human tasks exceed reviewer capacity at $3\times$ normal volume, then add value-based auto-approval thresholds and queue-age alarms.
- If a step's side effect is not idempotent, then it gets an idempotency key and a dedupe store, regardless of orchestrator guarantees.
- If executions can outlive a deployment cycle, then version workflow definitions and test in-flight migration explicitly.

Observability for workflows means business-level metrics, not only execution counts. Track cycle time per stage, queue age for human tasks, compensation rate, and the percentage of executions needing manual intervention, segmented by workflow version. A rising manual-intervention rate after a definition change is an early warning that automated paths are failing silently into operator queues. Export execution history to the log platform before console retention expires, because audit and dispute questions routinely arrive months after an execution finished, long past the window where the orchestrator console can answer them.

Execution-history search by business key — claim number, order id, application reference — should be designed in from the start, because support teams think in those identifiers, not in execution ARNs or run ids.

### Sources

- [AWS Step Functions developer guide](https://docs.aws.amazon.com/step-functions/latest/dg/welcome.html)
- [Azure Durable Functions overview](https://learn.microsoft.com/en-us/azure/azure-functions/durable/durable-functions-overview)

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
