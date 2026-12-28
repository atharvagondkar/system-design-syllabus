---
title: Batch and HPC-style compute per cloud
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 428
---
# Batch and HPC-style compute per cloud

> 18.1 Service mapping & compute across clouds · Priority P2

## Definition

Batch and HPC-style compute runs large numbers of finite jobs — simulations, rendering, genomics, ETL, model training sweeps — on fleets that scale from zero to thousands of nodes and back, using AWS Batch, GCP Batch / Cluster Toolkit, and Azure Batch (plus CycleCloud for traditional HPC schedulers).

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           | Batch and HPC-style compute per cloud  |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Unlike services, batch work has a deadline and a total work quantity, not a latency SLO per request. That makes it the natural home for spot capacity, queue-based admission and aggressive bin-packing: throughput per dollar over a window is the metric.

## How it works

Common shape: jobs submitted to queues with priority; a scheduler matches job resource requirements (vCPU, memory, GPU, licences) to pools; compute environments scale out on spot/on-demand mixes and scale to zero when queues drain. Array jobs fan one submission into thousands of tasks with an index environment variable.

- **AWS Batch**: job queues → compute environments (Fargate or EC2/spot fleets), job definitions as container specs, fair-share scheduling, multi-node parallel jobs with placement groups and EFA for tightly coupled MPI. Integrates with Step Functions for workflows and S3 for data staging.
- **GCP Batch**: managed job scheduling on Compute Engine VMs/containers, supports GPUs, spot, custom machine types; for classic HPC, Cluster Toolkit blueprints deploy Slurm clusters with Filestore/Parallelstore. Deadline-driven autoscaling is a first-class concept.
- **Azure Batch**: pools of VMs, job/task model with task dependencies, low-priority (spot) nodes; CycleCloud provisions Slurm/PBS/Grid Engine clusters for MPI workloads with InfiniBand VM series.

Tightly coupled HPC (MPI, CFD, weather) differs from embarrassingly parallel batch: it needs low-latency interconnect, gang scheduling (all nodes or none), and shared parallel filesystems (FSx for Lustre, Parallelstore, Azure NetApp Files / Managed Lustre). Loosely coupled work needs only object storage and idempotent tasks.

```
nodes_needed = total_core_hours / (window_hours × utilisation × cores_per_node)
spot_effective_throughput = nominal × (1 − interruption_rate × restart_cost_fraction)
```

Checkpointing converts interruptions from job loss to lost minutes; frameworks (PyTorch checkpointing, MPI ULFM, application-level restart files) must be designed in, not bolted on.

Cost governance for batch is queue economics: each queue gets a budget, a spot/on-demand mix and a maximum concurrency, and jobs carry project tags so core-hours land on the right cost centre. Deadline-aware scheduling inverts the usual logic — instead of asking how fast jobs can run, ask the latest start time and cheapest capacity mix that still finishes, then let the scheduler buy spot in cheap windows. Preemption policies let urgent production ETL displace exploratory sweeps, with checkpointed state making displacement cheap. Report cost per completed job and deadline hit-rate together; either metric alone invites gaming.

## Worked example

Hypothetical genomics pipeline: 50,000 samples × 2 core-hours = 100k core-hours, 24-hour deadline. At 85% utilisation need ~4,900 cores sustained ≈ 160 nodes of 32 vCPU. All-spot at 70% discount with 3% hourly interruption and 15-minute task granularity: expected rework ≈ 3% × 7.5 min average loss per task-hour ≈ 0.4% — trivial. Cost comparison (hypothetical): on-demand $0.05/core-hour → $5,000; spot $0.015 → $1,500. The design work is task granularity (5–30 min tasks balance overhead vs rework), data staging (reference genome cached on node-local SSD), and queue fairness between teams.

## Comparisons & trade-offs

| Dimension | AWS Batch | GCP Batch | Azure Batch / CycleCloud |
|---|---|---|---|
| Serverless option | Fargate compute envs | Container jobs on VMs | Container tasks on pools |
| MPI/HPC path | Multi-node jobs, EFA, FSx Lustre | Cluster Toolkit + Slurm | CycleCloud + Slurm/PBS |
| Scheduling | Fair-share, priorities | Priorities, deadlines | Job priorities, task deps |
| Spot integration | Spot fleets, capacity-optimised | Spot VMs | Low-priority nodes |
| Workflow pairing | Step Functions | Workflows / Composer | Data Factory / Logic Apps |

## Failure modes & traps

Tasks too large (one interruption loses hours) or too small (scheduler overhead dominates); data gravity ignored — compute far from the dataset, egress dominates; licence servers as hidden single points of failure for commercial solvers; no per-team quotas, one sweep starves production ETL; assuming spot capacity exists in one AZ/pool at deadline time; output written only at job end, so failures lose everything.

## Interview follow-ups

**Q: Batch vs Kubernetes Jobs?** A: Managed batch wins for queueing, spot fleet management and scale-to-zero without operating a cluster; K8s Jobs/Argo Workflows win when the platform already exists and jobs need cluster-local services.

**Q: Deadline at risk, queue deep. Options?** A: Widen spot pools across AZs/instance types, fall back to on-demand for the tail, preempt low-priority queues, split remaining work finer.

**Q: MPI job won't scale past 64 nodes.** A: Check interconnect (EFA/InfiniBand actually enabled), placement, parallel filesystem throughput, and Amdahl fraction in the code before buying more nodes.

**Q: Cost attribution per project?** A: Queue-per-team with tags/labels propagated to compute, budgets and showback on core-hours consumed.

**Q: Data staging strategy?** A: Stage-in from object storage to local NVMe/parallel FS, cache shared references, write results incrementally with checksums.

## Deep dive — derivations, edge cases and decision rules

Take rendering a $90$-minute film as the second workload, distinct from the genomics pipeline: $129{,}600$ frames at $24$ fps, averaging $2.5$ core-hours per frame, for $324{,}000$ core-hours total. The deadline is $10$ days, so sustained throughput must average $1{,}350$ cores at perfect utilisation, or about $1{,}688$ cores at $80\%$ utilisation. Frame times are heavy-tailed: the median frame takes $1$ core-hour, p95 takes $9$, and a few hero frames take $60$. Scheduling whole frames as indivisible tasks makes the tail, not the mean, set the finish time.

Amdahl-style reasoning applies to the serial fraction of scene preparation, licence checkout and compositing:

$$S(n)=\frac{1}{(1-f)+f/n},\qquad T_{\text{tail}}\approx \max_i t_i \text{ for indivisible tasks}$$

If $f=0.98$ of work parallelises, maximum speedup is $50\times$ no matter how many nodes are bought; a pipeline stage taking $2\%$ serial time on a $10$-day schedule consumes $4.8$ hours of critical path. Sensitivity to task granularity dominates cost. Splitting each frame into $16$ tiles reduces the longest indivisible unit from $60$ core-hours to under $4$, at the price of $2.07$ million tasks and duplicated scene loading per tile. If scene load is $90$ seconds per task, tile overhead adds $2.07\times10^6\times0.025\approx51{,}840$ core-hours, a $16\%$ tax. Caching the scene on node-local storage and scheduling tiles of the same frame onto the same node recovers most of that, which is a data-locality scheduling problem disguised as a compute problem.

Spot interruptions interact with the tail. With $3\%$ hourly interruption probability and $20$-minute tasks, expected rework stays near $0.5\%$, as before; but near the deadline, the last $100$ unfinished hero frames cannot be parallelised further, and one interruption on the critical path delays delivery directly. Deadline-aware schedulers therefore migrate the tail onto on-demand capacity progressively: spot for the bulk, guaranteed capacity for the final percentile. Licence servers impose another hard ceiling: if the renderer licence allows $2{,}000$ concurrent cores, buying $4{,}000$ cores of spot capacity yields queueing, not speed, and may breach licence terms if tokens are over-subscribed.

Data movement can quietly dominate. If each frame reads $8$ GB of textures and writes a $200$ MB image, aggregate reads are about $1.04$ PB before caching; at an effective $20$ GB/s from object storage that is $14.4$ hours of pure transfer, overlapped with compute only if prefetching works. Node-local caches with high hit rates turn this into a scheduling-affinity problem, while naive random placement re-reads textures constantly.

Rules: if the longest indivisible task exceeds $2\%$ of remaining schedule, then split tasks or start long tasks first. If licence concurrency is below fleet size, then cap queue concurrency at the licence limit. If time-to-deadline is under twice the p95 task duration, then move remaining work to on-demand. If scene or dataset load exceeds $10\%$ of task runtime, then enforce cache-aware placement. If serial fraction caps speedup below the deadline requirement, then optimise the serial stage instead of adding nodes.

Queue fairness becomes a deadline risk when multiple productions share the farm. A single urgent trailer render with $20{,}000$ core-hours can starve the feature film if priorities are static, while strict fairness can make both miss. Weighted fair sharing with deadline-aware boosts — priority rising as slack ratio falls — balances these. Define slack as time remaining divided by estimated remaining work at current allocation; when slack approaches one, the job is in danger regardless of its nominal priority. Expose that ratio per queue in dashboards, because core-hours consumed is a vanity metric beside probability of finishing on time.

Checkpoint and restart support in renderers is often partial: a frame interrupted at $90\%$ may restart from zero, unlike training jobs with frequent checkpoints. That asymmetry argues for smaller tiles on spot capacity and larger units on guaranteed capacity, mixing granularity by pool. Schedulers that support per-pool task sizing capture this; otherwise, set tile size from the spot pool's interruption behaviour, because rework concentrates there. Track wasted core-hours by pool as a first-class metric beside utilisation.

### Sources
- [What is AWS Batch](https://docs.aws.amazon.com/batch/latest/userguide/what-is-batch.html)
- [Google Cloud Batch overview](https://cloud.google.com/batch/docs/get-started)

## Cheat sheet

- Batch metric: throughput per dollar before a deadline; spot is the default fuel.
- Task granularity 5–30 min; checkpoint anything longer.
- MPI needs gang scheduling + interconnect + parallel FS; embarrassingly parallel needs object storage.
- AWS Batch / GCP Batch / Azure Batch; Slurm via Cluster Toolkit / CycleCloud.
- Fair-share queues and quotas prevent one team starving the fleet.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- AWS Documentation, Create an Amazon EKS Auto Mode cluster: https://docs.aws.amazon.com/eks/latest/userguide/create-cluster-auto.html
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
