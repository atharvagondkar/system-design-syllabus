---
title: Functions compared: Lambda vs Cloud Run functions vs Azure Functions
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 426
---
# Functions compared: Lambda vs Cloud Run functions vs Azure Functions

> 18.1 Service mapping & compute across clouds · Priority P1

## Definition

Functions-as-a-service — AWS Lambda, Cloud Run functions (GCP, formerly Cloud Functions), Azure Functions — runs event-triggered code snippets with per-invocation billing, automatic scaling to zero and hard execution limits. The unit of deployment is a handler, not a server or container you operate.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | Lambda vs Cloud Run functions vs Azure |
           |               Functions                |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Functions invert the cost model: idle costs nothing, and you pay for requests plus GB-seconds. That makes them ideal for spiky, event-shaped glue — webhooks, file processing, queue consumers — and awkward for steady high-throughput APIs, long jobs, or anything needing warm in-memory state.

## How it works

Platform differences that change designs:

- **Lambda**: 15-minute max duration, up to 10 GB memory (CPU scales with memory; ~1 vCPU per 1,769 MB), container images up to 10 GB, SnapStart for Java/Python/.NET cold-start reduction, provisioned concurrency for latency-critical paths. Event sources are the superpower: S3, DynamoDB Streams, Kinesis, SQS, EventBridge, API Gateway — with filtering and batching controls. Concurrency limits are account/region quotas (default 1,000, raisable); reserved concurrency protects downstream systems.
- **Cloud Run functions**: built on Cloud Run, so concurrency per instance (up to 1,000) and longer timeouts (up to 60 min for HTTP) blur into serverless containers; Eventarc delivers events from 130+ sources. Min instances control cold starts; CPU always-allocated option for background work.
- **Azure Functions**: Consumption plan (scale to zero, 5–10 min timeouts), Premium plan (pre-warmed instances, VNet integration, longer duration), Dedicated/App Service plan. Durable Functions adds stateful orchestration (chaining, fan-out/in, human interaction) as a programming model — a differentiator when workflows live in code.

Cold starts: runtime init + code load; JVM/.NET and VPC-attached Lambda historically worst, now mostly hundreds of ms to low seconds. Mitigations: smaller deployment packages, lazy SDK init, arm64 (Lambda Graviton, cheaper and often faster), provisioned/min instances for p99-sensitive paths — each converts variable cost back into fixed cost, so measure first.

```
cost/month ≈ requests × per_request_fee + requests × avg_duration_s × memory_GB × gb_second_rate
break-even vs container: when utilisation of an always-on instance exceeds ~30–50% (hypothetical rule of thumb)
```

Observability and deployment discipline differ from servers: structured logs with correlation IDs propagated from the event, metrics on duration/throttles/errors per function version, and aliases/versions for safe rollout (Lambda aliases with weighted traffic, Cloud Run revisions, Azure deployment slots on Premium). Infrastructure as code is non-negotiable — a function created in a console has unknown IAM, triggers and environment config, and cannot be reproduced in another region during an incident. Package dependencies in layers/shared libraries cautiously: shared layers couple release cycles of every consumer, so version and test them like public APIs.

## Worked example

Hypothetical image pipeline: 2M uploads/month trigger thumbnail + metadata extraction, 800 ms at 1 GB each. GB-seconds = 2M × 0.8 × 1 = 1.6M; at Lambda-like pricing (~$0.0000167/GB-s x86, less on arm64) ≈ $27 plus $0.40 request fees — trivially cheap, and zero when idle. Contrast a steady API at 500 rps × 100 ms × 512 MB: 500 × 2.6M s/month × 0.1 × 0.5 ≈ 65M GB-s ≈ $1,000+/month, where a few always-on containers would cost a fraction. Same technology, opposite verdicts — traffic shape decides.

## Comparisons & trade-offs

| Dimension | Lambda | Cloud Run functions | Azure Functions |
|---|---|---|---|
| Max duration | 15 min | 60 min (HTTP) | 10 min consumption; longer Premium |
| Concurrency model | 1 request/instance | Many per instance | Host scales instances |
| Event ecosystem | Deepest native sources | Eventarc | Event Grid, Service Bus, timers |
| Stateful workflows | Step Functions (separate) | Workflows (separate) | Durable Functions (in-code) |
| Cold-start control | Provisioned concurrency, SnapStart | Min instances | Premium pre-warmed |

## Failure modes & traps

Retry storms: async invocations retry, queues redeliver — handlers must be idempotent with deduplication keys. Downstream overload: functions scale faster than databases accept connections; cap concurrency and use proxies. Timeout mismatch: API Gateway's ~29 s integration limit vs Lambda's 15 min. Package bloat and init-time SDK calls inflating cold starts. Testing only locally, missing IAM/permission and event-shape differences. Cost surprise from memory over-provisioning "for CPU" without measuring duration change.

## Interview follow-ups

**Q: When do you refuse functions?** A: Steady high utilisation, >15-min jobs, heavy local state/GPU, strict p99 with unpredictable traffic where provisioned concurrency negates savings.

**Q: Exactly-once processing?** A: Not provided; design idempotent handlers, dedupe tables with TTL, and transactional outbox on the producer side.

**Q: Fan-out to 10k parallel tasks?** A: Queue + functions with reserved concurrency caps, or Step Functions Distributed Map / Durable Functions fan-out with aggregation.

**Q: Secrets and config?** A: Platform secret managers with caching in the execution environment; never environment-variable plaintext for real secrets.

**Q: Local development parity?** A: SAM/Functions Framework/Azure Functions Core Tools for shape, but integration-test in a sandbox account — event sources and IAM are where bugs live.

## Cheat sheet

- Lambda: 15 min, 10 GB, 1 req/instance, richest event sources, SnapStart/provisioned concurrency.
- Cloud Run functions: container-backed, high concurrency, 60-min HTTP.
- Azure: Consumption vs Premium; Durable Functions for in-code orchestration.
- Bill = requests + GB-seconds; steady load favours containers.
- Idempotency and concurrency caps are mandatory design elements.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- AWS Documentation, Create an Amazon EKS Auto Mode cluster: https://docs.aws.amazon.com/eks/latest/userguide/create-cluster-auto.html
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
