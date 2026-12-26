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
