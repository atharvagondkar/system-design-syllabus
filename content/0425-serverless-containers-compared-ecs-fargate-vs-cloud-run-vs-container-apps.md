---
title: Serverless containers compared: ECS/Fargate vs Cloud Run vs Container Apps
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 425
---
# Serverless containers compared: ECS/Fargate vs Cloud Run vs Container Apps

> 18.1 Service mapping & compute across clouds · Priority P0

## Definition

Serverless containers run container images without managing nodes: ECS on Fargate (AWS), Cloud Run (GCP) and Azure Container Apps scale instances per request or load, bill for allocated CPU/memory while running, and can scale to zero. You keep the container packaging model; the platform owns placement, patching and scaling.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | ECS/Fargate vs Cloud Run vs Container  |
           |                  Apps                  |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

It is the middle rung between functions and Kubernetes: arbitrary binaries, long requests and background workers, without node pools or cluster upgrades. The trade is a narrower feature surface — no DaemonSets, limited networking control, platform-specific scaling semantics.

## How it works

You supply an image, CPU/memory size, concurrency per instance, min/max instances and environment. The platform starts instances behind a load balancer, routes requests, and scales on concurrency, CPU or queue depth.

- **Cloud Run**: request-driven, up to ~80+ concurrent requests per instance (configurable), scale to zero, revisions with traffic splitting, CPU allocated only during requests by default (or always-on for background work). Jobs variant for batch. Second-generation execution environment gives fuller Linux compatibility.
- **ECS/Fargate**: task-based; a service keeps N tasks behind an ALB, scaling via Application Auto Scaling on CPU/memory/ALB request count. No native scale-to-zero for services (min tasks usually ≥1 per AZ for HA), no per-request billing — you pay per task-second allocated. More control: task networking (awsvpc), EFS mounts, sidecars, Service Connect.
- **Container Apps**: KEDA-based scaling (HTTP, queue, custom scalers), scale to zero, revisions, Dapr integration optional, jobs for event-driven batch. Environment-level VNet integration.

Cold starts: image pull + runtime start; large images and slow app boot dominate (seconds, not the sub-second of small functions). Mitigations: min instances ≥1, smaller images, lazy initialisation, CPU boost at startup (Cloud Run offers startup CPU boost).

Concurrency is the key economic knob. One instance handling 40 concurrent 200 ms requests needs far fewer instances than concurrency=1, but a single slow request then shares CPU with 39 others — set concurrency from measured CPU per request, not defaults.

```
instances_needed ≈ peak_rps × p50_latency_s / target_concurrency_per_instance
cost ≈ instances × (vCPU × rate_cpu + GB × rate_mem) × seconds_running
```

## Worked example

Hypothetical API: peak 2,000 rps, p50 latency 150 ms, 40 ms CPU per request. In-flight requests = 2,000 × 0.15 = 300. At concurrency 25/instance → 12 instances of 2 vCPU (CPU check: 2,000 × 0.04 = 80 vCPU-seconds/s → 40 instances at 2 vCPU if CPU-bound; so CPU, not concurrency, sizes the fleet — a common surprise). Off-peak 100 rps → Cloud Run/Container Apps scale toward 2–3 instances or zero; Fargate service floor of, say, 6 tasks across AZs keeps paying. If traffic is steady 24×7 at high utilisation, compare against Kubernetes/EC2 where reserved capacity beats per-second serverless rates.

Identity and secrets follow the platform pattern: IAM task roles (Fargate), service accounts (Cloud Run), managed identity (Container Apps) — never baked-in keys. Observability is similarly native: CloudWatch Logs/Container Insights, Cloud Logging with request logs joined to revisions, Azure Monitor/Log Analytics. For private dependencies, all three can egress into a VPC/VNet, but inbound private-only ingress differs: internal ALB for Fargate, internal ingress setting plus VPC-SC considerations for Cloud Run, internal environment for Container Apps. Check these seams before committing, because they decide whether the service can sit behind your existing network controls.

## Comparisons & trade-offs

| Dimension | Fargate (ECS) | Cloud Run | Container Apps |
|---|---|---|---|
| Scaling signal | CPU/mem/ALB metrics | Request concurrency | KEDA scalers (HTTP/queue) |
| Scale to zero | No (services) | Yes | Yes |
| Max request duration | ALB-bound, long-lived OK | Up to 60 min | Ingress-bound, jobs for long |
| Background work | Sidecars, any process | Always-on CPU option, Jobs | Jobs, Dapr actors |
| Networking | Full VPC task ENIs | VPC egress connector/Direct VPC | VNet-integrated environment |

## Failure modes & traps

Setting concurrency=1 by habit and paying 10×; CPU throttling between requests breaking background threads (Cloud Run default); image size inflating cold starts; Fargate task placement failures from subnet IP exhaustion; assuming scale-to-zero is free when p99 latency SLO forbids cold starts; WebSocket/long-poll workloads hitting request timeouts; per-instance connection pools multiplying into database connection storms as instances scale.

## Interview follow-ups

**Q: Serverless containers vs Kubernetes?** A: Choose serverless until you need custom networking, DaemonSets, GPU topology control or steady-state cost optimisation; Kubernetes wins on control, loses on ops surface.

**Q: How do you handle a 10-minute job?** A: Jobs variants (Cloud Run Jobs, Container Apps Jobs, ECS RunTask) triggered by queue/scheduler, not HTTP requests.

**Q: Database connections at scale?** A: Cap pool per instance (e.g. 5), compute max instances × pool vs DB limit, add a proxy (RDS Proxy, Cloud SQL connector, PgBouncer) when the product exceeds it.

**Q: Blue/green deploys?** A: Revisions with traffic weights (Cloud Run, Container Apps); ECS via CodeDeploy blue/green with ALB target groups.

**Q: When is Fargate the wrong pick despite AWS?** A: Spiky low-volume HTTP APIs wanting scale-to-zero and per-request billing — App Runner or Lambda fits better; Fargate suits steady services.

## Deep dive — derivations, edge cases and decision rules

Use a payment-webhook receiver as the second example, unlike the steady API above. Traffic averages $40$ requests/s but spikes to $3{,}000$ requests/s for $90$ seconds when a payment provider retries a backlog. Each request verifies a signature ($15$ ms CPU), writes an idempotency record, enqueues work, and returns; p50 latency is $60$ ms, mostly waiting on the database. Little's law gives in-flight concurrency $L=\lambda W$: at peak, $3{,}000\times0.06=180$ concurrent requests. CPU demand is $3{,}000\times0.015=45$ vCPU. An instance shape with $2$ vCPU and concurrency $30$ therefore needs $\max(180/30,\ 45/2)=23$ instances at peak, so CPU binds again, but only slightly.

$$N=\max\left(\frac{\lambda W}{c_{\text{instance}}},\ \frac{\lambda t_{\text{CPU}}}{v_{\text{instance}}}\right),\qquad C_{\text{floor}}=N_{\min}\cdot p_{\text{instance}}\cdot T$$

Sensitivity to latency is where platforms diverge. If the database slows and $W$ rises to $300$ ms while CPU per request stays flat, concurrency demand becomes $900$, requiring $30$ instances at concurrency $30$; raising per-instance concurrency to $80$ would keep the fleet near the CPU bound of $23$, provided memory per request allows it. At $8$ MB of request-scoped memory, $80$ concurrent requests need $640$ MB plus runtime overhead, feasible in a $2$ GB instance; at $40$ MB each, they need $3.2$ GB and the instance OOM-kills under exactly the spike it was meant to absorb. Concurrency is thus a memory-safety setting as much as an economic one.

Scale-to-zero economics also invert under retry storms. Keeping $N_{\min}=3$ warm instances at a hypothetical USD 0.09/instance-hour costs about USD 197/month, trivial beside a missed webhook deadline that triggers provider retries and duplicate downstream work. But cold-start behaviour during the spike matters more than the floor: if new instances take $8$ seconds to pull a $1.8$ GB image and boot, the first $8$ seconds of a $90$-second burst queue behind warm capacity, and provider timeouts at $5$ seconds generate yet more retries, a positive feedback loop. Slim images, lazy imports and startup CPU boost attack the same term from different sides.

Failure modes include connection multiplication: $23$ instances each opening a $20$-connection pool present $460$ connections to a database capped at $300$, so the receiver fails by exhausting its own dependency. Queue-based smoothing helps only after acceptance; the synchronous signature check and idempotency write remain exposed. Regional instance caps and per-service concurrency quotas can also bind before CPU does, turning an autoscaling success story into throttling at the platform edge.

Rules: if p99 latency is dominated by downstream waits, then raise per-instance concurrency only after checking memory per request at that concurrency. If burst duration is shorter than cold-start time multiplied by ten, then pay for minimum instances. If maximum instances multiplied by pool size exceeds $70\%$ of database connections, then insert a proxy or shrink pools. If requests carry strict provider deadlines, then shed non-critical work synchronously and enqueue everything else. If traffic becomes steady above roughly $60\%$ utilisation all day, then re-price against Kubernetes or VMs instead of assuming serverless remains cheaper.

Queueing delay before instance start is the metric that ties these numbers together. If arrivals spike to $3{,}000$ requests/s while warm capacity handles $400$ requests/s and autoscaling adds capacity linearly over $60$ seconds, backlog grows by roughly the integral of the deficit, on the order of $78{,}000$ requests, and the last of them waits far beyond provider deadlines even though average capacity eventually suffices. Pre-warming on schedule, when provider retry windows are predictable, or accepting webhooks into a durable queue with a minimal synchronous check, both attack the integral rather than the peak. Report time-to-absorb-burst alongside instance counts in every load test.

Idempotency storage sizing is easy to overlook in this design. At $3{,}000$ webhooks/s during bursts and $40$/s normally, retaining deduplication keys for $72$ hours means roughly $10$ million live keys; at $200$ bytes each with index overhead, that is several GB, trivial for a managed key-value store but painful if kept in the transactional database's hot table. Expire keys by TTL aligned to the provider's retry horizon, and partition by provider event ID so burst writes do not hotspot one shard.

### Sources
- [Cloud Run documentation](https://cloud.google.com/run/docs)
- [AWS Fargate for Amazon ECS](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/AWS_Fargate.html)

## Cheat sheet

- Cloud Run: concurrency-driven, scale-to-zero, revisions. Fargate: task-second billing, no zero. Container Apps: KEDA scalers, scale-to-zero.
- Size by CPU-seconds first: `rps × cpu_per_request`; concurrency second.
- Cold start = image pull + boot; min-instances trades money for p99.
- Watch DB connections: max_instances × pool_size.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- AWS Documentation, Create an Amazon EKS Auto Mode cluster: https://docs.aws.amazon.com/eks/latest/userguide/create-cluster-auto.html
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
