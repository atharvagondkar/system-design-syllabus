---
title: VMs and GPU fleets per cloud: instance families, spot/preemptible, reservations
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 427
---
# VMs and GPU fleets per cloud: instance families, spot/preemptible, reservations

> 18.1 Service mapping & compute across clouds · Priority P0

## Definition

VM and GPU fleet design is choosing instance families, purchase models (on-demand, spot/preemptible, reservations/committed use) and placement across AWS EC2, GCP Compute Engine and Azure VMs to meet performance per dollar for workloads that need machines — training, inference, HPC, stateful systems, licensed software.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  instance families, spot/preemptible,  |
           |              reservations              |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Clouds sell the same silicon under different names and discount structures. The skill is mapping workload shape (CPU:memory ratio, GPU type/count, network bandwidth, local NVMe, interconnect) to families, then layering purchase models: reserve the floor, spot the elastic part, on-demand the rest.

## How it works

Family mapping (representative): general purpose — EC2 M7i/M8g, GCP N2/N4/C4, Azure D-series; compute-optimised — C7i, C2/C3, F-series; memory-optimised — R7i/X2, M3, E/M-series; storage — I4i, Z3, L-series; GPU inference — G6/G6e (L4/L40S), GCP G2/G4, Azure NC/ND with T4/L4; GPU training — P5 (H100), P5e/P6 (H200/B200), GCP A3/A4, Azure ND H100/H200/B200 series. ARM options (Graviton, Axion/Tau, Cobalt) typically give 20–40% better price-performance for portable Linux workloads.

Purchase models:
- **Spot / preemptible**: 60–90% discounts, reclaimable with short notice (AWS ~2 min warning, GCP preemptible 30 s, Spot VMs similar). GCP Spot VMs removed the old 24-hour cap. Suitable for checkpointable training, batch, stateless fleets behind load balancers with capacity diversification across pools/AZs.
- **Reservations / committed-use discounts / Savings Plans**: 30–72% off for 1–3 year commitments. AWS Savings Plans (compute-flexible) vs EC2 Instance Savings Plans; GCP committed-use discounts (resource- or spend-based); Azure Reservations and Savings Plans. GPU capacity reservations (AWS Capacity Blocks for ML, GCP reservations, Azure capacity reservation groups) guarantee scarce accelerators for a window — often the only way to get H100/B200 fleets at all.
- **On-demand**: the flexible remainder; also the price ceiling spot should never approach.

GPU fleet specifics: interconnect decides training scaling — NVLink within node, InfiniBand/EFA (AWS), GPUDirect-TCPX/TCPXO or InfiniBand (GCP), InfiniBand (Azure ND) between nodes. Placement groups / compact placement / proximity placement groups keep nodes physically close. Quotas are the real gate: GPU quota requests need lead time and business justification in every cloud.

```
effective_cost = floor_capacity × reserved_rate + elastic × spot_rate + burst × on_demand_rate
spot_saving_realised ≈ discount × (1 − interruption_overhead − checkpoint_loss_fraction)
```

Placement and failure domains matter as much as family choice. Spread stateless fleets across at least three AZs with anti-affinity; use placement groups only where latency or bandwidth demands physical proximity, because they concentrate failure. For GPU training, topology-aware scheduling (rack/NVLink domain awareness) can matter more than raw node count: a job spanning distant racks pays all-reduce latency on every step. Capacity planning should track quota headroom per family/region as an SLO — running at 95% of GPU quota means the next launch or failover has nowhere to go, and quota increases are negotiated, not instant.

## Worked example

Hypothetical inference fleet: baseline 40 GPU nodes 24×7, daytime peak 90, batch embeddings overnight on spot. Reserve 40 nodes 1-year at ~40% off; run 50 peak nodes on-demand (or spot with fallback for stateless inference behind a queue); overnight batch on spot at 70% off with checkpointing every 10 minutes. Blended saving vs all-on-demand ≈ 0.44×40% + batch share — roughly 30–40% total. If spot interruption rate is 5%/hour and restart costs 3 minutes, overhead ≈ 0.25% of capacity — negligible; if checkpoint loss is 10 minutes of a 30-minute job, spot is a false economy until checkpointing improves.

## Comparisons & trade-offs

| Dimension | AWS | GCP | Azure |
|---|---|---|---|
| Spot notice | ~2 min | ~30 s | ~30 s |
| Commitment flexibility | Savings Plans | Spend/resource CUDs | Reservations + Savings Plans |
| GPU capacity guarantee | Capacity Blocks | Reservations, future reservations | Capacity reservation groups |
| ARM offering | Graviton (broad) | Axion, Tau T2A | Cobalt |
| HPC interconnect | EFA | InfiniBand / GPUDirect | InfiniBand (ND) |

## Failure modes & traps

Single-pool spot fleets wiped out by one capacity reclaim; reserving last generation's GPU for 3 years while price-performance moves 2×; ignoring data-transfer and storage costs around "cheap" compute; quota discovered at launch week; training jobs without checkpoint/resume on spot; instance-store NVMe treated as durable; licence constraints (Windows/SQL/Oracle) silently dictating family choice.

## Interview follow-ups

**Q: Spot for production inference?** A: Yes for stateless replicas with multi-pool diversification, graceful drain and on-demand floor; no for single-replica or stateful primaries.

**Q: How much to reserve?** A: The p10–p25 of sustained demand over the commitment term, re-forecast quarterly; over-reserving is the classic FinOps failure.

**Q: GPU quota denied in region X?** A: Multi-region design, capacity reservations, smaller/older GPU tiers, managed inference APIs as bridge, escalate via account team with committed spend.

**Q: ARM migration risk?** A: Native dependencies and performance libraries; test with canary fleets, keep x86 fallback pools.

**Q: Measure fleet efficiency?** A: Cost per unit of work (per 1k requests, per training token), utilisation histograms, spot interruption loss — not raw instance count.

## Deep dive — derivations, edge cases and decision rules

For a second scenario, size a training fleet rather than the inference fleet above: a $14$-day run on $64$ GPU nodes, checkpointing to object storage, with spot capacity available at a $65\%$ discount but an interruption hazard of $\lambda=0.04$ per node-hour. Checkpointing itself takes $4$ minutes of partially lost throughput. The classic Young/Daly approximation balances checkpoint cost against expected lost work:

$$\tau^{*}\approx\sqrt{2\,C\,M},\qquad M=1/\lambda=25\text{ h},\quad C=4\text{ min}$$

Here $\tau^{*}\approx\sqrt{2\times0.0667\times25}\approx1.83$ hours between checkpoints. Checkpointing every $15$ minutes would waste $4/15\approx27\%$ of throughput on checkpoint overhead if fully synchronous; every $4$ hours risks losing an average of $2$ hours of work per interruption across the gang, because one node loss typically stalls or restarts the whole job. Sensitivity matters: if asynchronous checkpointing cuts effective cost $C$ to $30$ seconds, optimal interval falls to about $0.65$ hours. If interruption hazard doubles to $0.08$ per node-hour during a capacity crunch, $M$ halves and $\tau^{*}$ shrinks by $\sqrt{2}$, to roughly $1.3$ hours. The formula assumes independent failures; correlated spot reclamation violates that, which is why diversification across pools and AZs is a statistical necessity, not a nicety.

Expected spot economics must include restart and re-warm time. Suppose each interruption costs $12$ minutes of fleet-wide progress including checkpoint reload and data-loader warm-up, and interruptions arrive as a Poisson process with fleet hazard $64\times0.04=2.56$ events/hour if any node loss restarts everyone. That is catastrophic: expected useful fraction collapses. Real systems avoid this through elastic training, spare nodes and partial restarts, or by using spot only for workers whose loss is absorbed. If instead $8$ spare nodes let the job continue at $64$ workers while replacements join, interruption cost becomes a capacity tax of $8/72\approx11\%$ extra nodes, still far below the $65\%$ discount. The architecture of failure absorption decides whether spot is brilliant or unusable.

Reservations carry the opposite risk. Committing to $64$ nodes for three years at a $45\%$ discount looks attractive until a new GPU generation delivers $1.8\times$ throughput per dollar after $14$ months; the remaining commitment then overpays relative to market by roughly $(1.8-1)/1.8\approx44\%$ on the migrated share. Shorter capacity blocks for the $14$-day run, or one-year commitments only for the floor of inference demand, cap that obsolescence exposure. Quota and capacity reservations also interact: a discount without guaranteed capacity is a coupon, not a fleet.

Rules: if checkpoint cost exceeds $5\%$ of the checkpoint interval, then make checkpointing asynchronous before shortening the interval. If one node loss restarts the whole gang, then use reserved or on-demand capacity, or redesign for elastic membership. If spot discount is under $40\%$ after restart overhead, then prefer committed capacity for predictability. If a new accelerator generation is expected within the commitment term, then shorten terms or negotiate exchange rights. If quota headroom is below $20\%$ for the chosen family and region, then secure capacity reservations before announcing launch dates.

Placement topology can dominate purchase model. Sixty-four nodes spread across racks with oversubscribed network links may deliver less training throughput than $56$ nodes in a compact placement with full bisection bandwidth, because all-reduce time is set by the slowest link. Benchmark scaling efficiency at $8$, $16$, $32$ and $64$ nodes before committing; if efficiency at $64$ nodes is $62\%$ while at $32$ it is $85\%$, the larger fleet buys only $1.46\times$ throughput for $2\times$ cost. Sometimes two independent $32$-node runs exploring different hyperparameters produce more value than one $64$-node run, a scheduling insight no discount table captures.

Data staging can strand the fleet similarly. If each training epoch reads $40$ TB from object storage and aggregate network throughput into the fleet is $200$ Gbps, staging alone needs about $27$ minutes per epoch unless data is cached on local NVMe or streamed with prefetch. GPU utilisation dashboards will show mysterious dips at epoch boundaries. Size storage throughput as part of fleet design, and prefer instance families whose local storage and network bandwidth match the accelerator count, rather than maximising GPU count per node in isolation.

### Sources
- [Amazon EC2 Spot Instances](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/using-spot-instances.html)
- [Google Cloud Spot VMs](https://cloud.google.com/compute/docs/instances/spot)

## Cheat sheet

- Reserve the floor, spot the elastic, on-demand the burst.
- Spot discounts 60–90%; notice windows: AWS ~2 min, GCP/Azure ~30 s.
- GPU training lives or dies on interconnect + quota + capacity reservations.
- ARM (Graviton/Axion/Cobalt) ≈ 20–40% price-performance for portable code.
- Checkpointing quality decides whether spot savings are real.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- AWS Documentation, Create an Amazon EKS Auto Mode cluster: https://docs.aws.amazon.com/eks/latest/userguide/create-cluster-auto.html
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
