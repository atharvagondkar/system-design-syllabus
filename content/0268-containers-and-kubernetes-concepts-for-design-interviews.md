---
title: Containers and Kubernetes concepts for design interviews
group: 13 · Architecture patterns
order: 268
---
# Containers and Kubernetes concepts for design interviews

> 13.2 Tenancy, regions & platforms · Priority P1

## Definition

A container packages an application with its dependencies into an image that runs as an isolated process sharing the host kernel, bounded by cgroups (CPU/memory) and namespaces (network, filesystem, PID). Kubernetes is a declarative orchestrator: you state desired state (N replicas of this image, with these resources), and controllers continuously reconcile actual state toward it across a cluster of nodes. For design interviews you need the vocabulary and the failure semantics — pods, services, ingress, autoscaling, scheduling — not YAML syntax.

## Intuition

Think of Kubernetes as an operating system for a datacentre. The pod is the process, the service is a stable virtual IP/DNS name in front of a changing set of processes, the scheduler is the CPU scheduler deciding placement, and controllers are daemons that restart, reschedule, and scale. Every concept exists because individual machines and processes are assumed to die routinely.

## Diagram

```
[Pods: requests/limits] --> [Node] --> [Cluster]
[HPA: CPU/queue signal] --> [Scale replicas]   readiness gates traffic
```

## How it works / Formal theory

A **pod** is the smallest deployable unit: one or more co-located containers sharing network namespace and volumes, with a single IP. Pods are ephemeral; a **Deployment** manages a ReplicaSet that keeps N pods alive and performs rolling updates. A **Service** (ClusterIP, NodePort, LoadBalancer) gives a stable endpoint and load-balances across healthy pods selected by labels; **Ingress** adds L7 HTTP routing, TLS termination, and host/path rules in front of services. **ConfigMaps/Secrets** inject configuration; **PersistentVolumes/Claims** abstract storage so stateful pods can reattach disks after rescheduling.

Scheduling and resources drive most interview depth. Each container declares **requests** (guaranteed, used by the scheduler for placement and bin-packing) and **limits** (hard ceiling; exceeding CPU limit throttles, exceeding memory limit OOM-kills). Quality-of-service classes follow: Guaranteed (requests = limits), Burstable, BestEffort — eviction order under node pressure runs in reverse. The **Horizontal Pod Autoscaler** scales replicas on metrics:

```
desired_replicas = ceil(current_replicas x current_metric / target_metric)
e.g. CPU at 90% vs 60% target, 10 replicas -> ceil(10 x 1.5) = 15
```

Cluster autoscaling adds/removes nodes when pods cannot schedule or nodes sit idle. **Liveness probes** restart hung containers; **readiness probes** remove pods from service endpoints until they can serve — confusing the two causes cascading restarts during deploys. Rolling updates are governed by `maxSurge`/`maxUnavailable`; pod disruption budgets limit voluntary evictions so maintenance never takes a service below quorum.

## Worked example

Hypothetical: an API needs 3,000 req/s; load testing shows one pod (request 0.5 CPU, limit 1 CPU) sustains 300 req/s at 60% CPU. Baseline replicas = 3,000 / 300 = 10. Set HPA target 60% CPU, min 10, max 40. A 3x spike drives CPU toward saturation; HPA computes ceil(10 × 180/60) = 30 replicas, but new pods need image pull + readiness (~30–60 s), during which latency rises — so you also keep headroom: run min 14 replicas (40% spare) or scale on a leading indicator like queue depth or requests-per-pod. Node maths: pods request 0.5 CPU and 512 MiB; a 4-vCPU/16 GiB node fits floor(4/0.5) = 8 pods by CPU (less after system reservations), so 30 pods need ~5 nodes plus failure headroom — an N+1 node so losing one node reschedules without breaching capacity.

## Comparisons & trade-offs

| Concept | Kubernetes | Managed containers (ECS/Cloud Run) | VMs |
| --- | --- | --- | --- |
| Unit | Pod | Task/service instance | Machine |
| Portability | High, multi-cloud | Provider-specific | Image-level |
| Ops burden | Highest (upgrades, networking) | Low | High |
| Scaling speed | Seconds–minutes | Seconds | Minutes |
| Density | High bin-packing | Medium | Low |
| Control (GPU, kernel, network) | Deep | Limited | Full |

Within Kubernetes: Deployment (stateless, interchangeable pods) vs StatefulSet (stable identity, ordered start, per-pod storage — databases, Kafka) vs DaemonSet (one per node — log/metrics agents) vs Job/CronJob (run-to-completion).

## Failure modes & traps

- **Requests too low, limits too high**: scheduler overpacks nodes; under load everything throttles or OOM-kills together.
- **No readiness probe** (or readiness = liveness): traffic hits pods still warming caches; a bad deploy restart-loops the whole fleet.
- **Autoscaling on lagging CPU** for spiky traffic; the spike is over, or the damage done, before replicas arrive. Pre-scale or scale on queue/request rate.
- **Single replica + disruption**: node maintenance or a rolling update takes the service down; disruption budgets and ≥3 replicas across zones are the fix.
- **State in pods**: local disk disappears on reschedule; anything durable belongs in a database, object store, or properly replicated StatefulSet.
- **Resource starvation by neighbours**: BestEffort batch jobs evicted first — by design — but without limits they can starve latency-sensitive pods.
- Treating Kubernetes as the answer to every design prompt; for small teams managed containers or FaaS deliver the same architecture with far less operational surface.

## Interview follow-ups

**Q: A pod keeps OOM-killing. Steps?** A: Check memory limit vs actual working set, look for leaks or unbounded caches/queues, raise limit and request together, add backpressure; OOMKill is a limit breach, eviction is node pressure — different signals.
**Q: How do rolling deploys avoid downtime?** A: maxSurge adds new pods before removing old, readiness gates traffic, connection draining on termination (preStop + SIGTERM grace), and automated rollback on error-rate breach.
**Q: Design for a node/AZ failure.** A: Replicas spread by topology constraints across zones, N+1 capacity headroom, disruption budgets, stateless tiers reschedule; stateful tiers rely on their own replication, not Kubernetes magic.
**Q: HPA vs cluster autoscaler?** A: HPA adds pods; if they cannot schedule, cluster autoscaler adds nodes. Both have lag, so capacity planning still needs headroom.
**Q: When is Kubernetes overkill?** A: Few services, small team, spiky low traffic — managed container platforms give scaling and deploys without running a control plane.

## Cheat sheet

- Pod = ephemeral co-located containers; Deployment keeps N alive; Service = stable endpoint; Ingress = L7 routing/TLS.
- Requests schedule, limits cap: CPU over limit throttles, memory over limit OOM-kills.
- HPA: desired = ceil(current × metric/target); mind pod startup lag, keep headroom.
- Readiness gates traffic, liveness restarts; never conflate them.
- StatefulSet for identity+storage, DaemonSet per node, Job for batch.
- Spread across zones, N+1 nodes, disruption budgets for maintenance.
