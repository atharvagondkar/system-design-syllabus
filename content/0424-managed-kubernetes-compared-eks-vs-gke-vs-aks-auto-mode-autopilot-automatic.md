---
title: Managed Kubernetes compared: EKS vs GKE vs AKS (+ Auto Mode/Autopilot/Automatic)
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 424
---
# Managed Kubernetes compared: EKS vs GKE vs AKS (+ Auto Mode/Autopilot/Automatic)

> 18.1 Service mapping & compute across clouds · Priority P0

## Definition

Managed Kubernetes — EKS (AWS), GKE (GCP), AKS (Azure) — outsources the control plane (API server, etcd, scheduler) while differing in how much node management, networking, identity and upgrade automation they absorb. The modern axis is the "auto" tiers: EKS Auto Mode, GKE Autopilot, AKS Automatic, which also manage nodes and much of the platform add-on stack.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |       EKS vs GKE vs AKS (+ Auto        |
           |       Mode/Autopilot/Automatic)        |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Kubernetes itself is portable; everything around it is not: CNI behaviour, load-balancer integration, workload identity, storage classes, and who patches nodes at 3 a.m. Choosing between EKS/GKE/AKS is mostly choosing the surrounding cloud, then choosing standard vs auto mode is choosing how much platform engineering you staff.

## How it works

Standard mode: provider runs control plane across AZs; you own node pools (instance types, AMIs/images, scaling via Cluster Autoscaler/Karpenter), add-ons (CNI, CSI, ingress), and upgrade cadence within the provider's version-skew window. Auto modes invert this: the provider provisions nodes from pod requirements, manages core add-ons, enforces some best practices, and bills with a management premium on compute.

Provider specifics that change designs:
- **GKE**: Autopilot is the flagship — pod-level billing requests, enforced security posture, no node SSH; Standard allows node customisation. GKE historically leads on upgrade automation (release channels) and multi-cluster tooling (fleet management). Dataplane V2 (eBPF/Cilium-based) for network policy and observability.
- **EKS**: Auto Mode (2024+) manages nodes, storage and load balancing via Karpenter-derived provisioning; standard EKS leans on Karpenter + AWS Load Balancer Controller + EBS/EFS CSI. IRSA / Pod Identity binds IAM roles to service accounts. Control plane is fully opaque; you pay per cluster-hour.
- **AKS**: Automatic mode bundles node autoprovisioning (Karpenter-based), managed add-ons and guardrails; standard AKS offers Azure CNI (pods get VNet IPs — IP planning matters) or kubenet overlay. Entra ID workload identity; Azure Policy integration is first-class.

Networking deltas: AWS VPC CNI gives pods VPC IPs (IP exhaustion in small subnets is a classic EKS failure; prefix delegation mitigates). GKE alias IPs from secondary ranges. AKS Azure CNI similar IP pressure; overlay mode relieves it. Load balancing: cloud controller managers translate Service/Ingress/Gateway API into ALB/NLB, Google Cloud LB, or Azure LB/App Gateway — annotations and feature parity differ, so ingress manifests are the least portable YAML you own.

Upgrades: all three force eventual version upgrades (Kubernetes supports ~14 months per minor version); GKE release channels and AKS auto-upgrade channels automate this, EKS requires more deliberate planning, and auto modes narrow the customisation that blocks upgrades.

## Worked example

Hypothetical: 200 microservices, 3,000 pods, peak 400 nodes of 8 vCPU. Standard mode with Karpenter-style bin-packing at 70% utilisation vs Autopilot/Auto at a hypothetical 10–15% compute premium but near-zero node ops. If platform team time is 1.5 engineers on node lifecycle, patching and add-on upgrades, the premium on, say, $60k/month compute ($6–9k) is cheaper than the headcount — until workloads need custom kernels, GPU topology control, DaemonSets the auto tier restricts, or spot strategies the provider's provisioner cannot express. Decision rule: auto by default; standard where a named constraint (GPU, Windows nodes, custom CNI, extreme bin-packing) demands it.

## Comparisons & trade-offs

| Dimension | EKS | GKE | AKS |
|---|---|---|---|
| Auto tier | Auto Mode | Autopilot | Automatic |
| Node provisioner | Karpenter (both modes) | Autopilot / NAP | Karpenter-based NAP |
| Workload identity | IRSA, Pod Identity | Workload Identity Federation | Entra Workload ID |
| Pod networking | VPC CNI, prefix delegation | Alias IPs, Dataplane V2 | Azure CNI / overlay |
| Upgrade automation | Manual-leaning | Release channels | Auto-upgrade channels |
| Restriction risk in auto | Fewer DaemonSet freedoms | No privileged/host access | Guardrailed defaults |

## Failure modes & traps

Subnet IP exhaustion from pod-IP networking; etcd/API limits hit by chatty controllers or huge Secrets; upgrade skew — add-ons pinned to old versions blocking control-plane upgrades; spot node pools without PodDisruptionBudgets causing correlated evictions; assuming Helm charts port cleanly (storage classes, ingress annotations, identity annotations all differ); running stateful workloads without testing AZ-loss behaviour of CSI volumes (zonal disks do not follow pods).

## Interview follow-ups

**Q: Autopilot vs Standard for GPU inference?** A: Check GPU availability, driver control and topology features in the auto tier first; many teams run Standard node pools for GPUs beside Autopilot for the rest, or a separate cluster.

**Q: How do you make clusters portable across clouds?** A: Gateway API over vendor ingress annotations, external-secrets + workload identity abstraction, CSI-standard storage classes, GitOps for add-ons; accept identity/networking as the non-portable seam.

**Q: Cluster upgrade strategy?** A: Release channels with surge upgrades, PDBs everywhere, staging cluster one minor version ahead, add-on compatibility matrix checked in CI.

**Q: Multi-cluster vs one big cluster?** A: Blast radius and quota/API limits favour several clusters by environment/team; fleet tooling (GKE fleets, Argo CD ApplicationSets) keeps them uniform.

**Q: Cost levers?** A: Bin-packing, spot/preemptible pools for stateless tiers, scale-to-zero node pools, right-sized requests (VPA recommendations), auto-tier premium weighed against ops time.

## Cheat sheet

- Auto tiers: EKS Auto Mode, GKE Autopilot, AKS Automatic — provider owns nodes + core add-ons.
- Pod IPs: VPC CNI / alias IPs / Azure CNI — plan subnet sizes for pods, not nodes.
- Identity: IRSA/Pod Identity, Workload Identity, Entra Workload ID — annotations are not portable.
- Zonal CSI disks pin stateful pods to an AZ; test node/AZ loss.
- Decide auto vs standard per named constraint, not by habit.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- AWS Documentation, Create an Amazon EKS Auto Mode cluster: https://docs.aws.amazon.com/eks/latest/userguide/create-cluster-auto.html
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
