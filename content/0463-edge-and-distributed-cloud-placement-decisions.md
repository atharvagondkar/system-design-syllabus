---
title: Edge and distributed cloud placement decisions
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 463
---

## Definition

Edge and distributed cloud placement is the decision of where compute and data physically run along a spectrum: central cloud regions, provider edge locations and points of presence, metro or 5G edge zones, customer premises, and the device itself. Services such as AWS Wavelength and Local Zones, Azure Edge Zones and private MEC, and Google Distributed Cloud Edge place infrastructure closer to users or equipment than a region. Placement is driven by latency budgets, bandwidth cost, data residency, and disconnected operation, and it is paid for in fleet fragmentation: every additional placement tier is another fleet to patch, observe, and keep consistent.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  Edge and distributed cloud placement  |
           |               decisions                |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Light in fibre travels roughly 100 km per millisecond round trip once routing overhead is included, so geography is a hard floor under latency. If a control loop needs a 10 ms round trip, the compute must sit within a few hundred kilometres, no matter how fast the code is. But most applications do not need that: a 50-100 ms budget is served by a well-chosen region. Edge placement earns its complexity only when physics, bandwidth economics, or regulation rules the region out, and the first design task is proving which constraint actually binds.

## How it works / Formal theory

Start from the latency budget and subtract everything that is not network:

```text
network_budget_ms = total_budget - client_processing - server_processing - queueing_margin
max_distance_km   approx network_budget_ms x 100   (round-trip fibre, optimistic)
```

A 20 ms budget with 8 ms of processing leaves 12 ms for network, implying placement within roughly 1,000 km and realistically much closer once last-mile and routing detours count. Bandwidth economics use a similar test: if devices generate far more data than the insight extracted from it, filter and aggregate at the edge and ship summaries. A camera producing 5 Mbps continuously is about 54 GB per day; shipping motion events and thumbnails might be 1% of that.

Placement tiers trade capability for proximity. Regions offer the full service catalogue and cheapest unit compute. Local Zones and edge zones offer a subset, mainly compute and storage, with region-attached control planes. On-premises edge offers full locality and disconnected operation but customer-operated hardware. Device compute offers zero network latency and the weakest hardware and update story. Consistency design follows placement: edge sites usually hold caches, replicas, or partitioned state with asynchronous sync to the region, because synchronous consensus across many edge sites destroys the latency benefit. Fleet management, signed artifacts, staged rollout with automatic rollback, and per-site health telemetry are prerequisites, not enhancements.

## Worked example

Hypothetical: a logistics firm tracks forklifts in 40 warehouses and wants collision alerts within 50 ms of a proximity event. Cloud region round trip from the furthest warehouse measures 70 ms p95 before processing, so region-only fails the budget. Design: a small edge cluster per warehouse runs the alerting service and a local event store; the region receives aggregated telemetry and manages model and config rollout. Alerts are computed and delivered locally, so a WAN outage degrades analytics, not safety. Cost check: 40 small clusters cost more per unit compute than the region, but shipping raw sensor streams from 40 sites would cost more in bandwidth and still miss latency. Placement follows the constraint, and only the alerting slice moves to the edge.

## Comparisons & trade-offs

| Tier | Typical added latency | Service breadth | Operated by | Fits |
|---|---|---|---|---|
| Central region | 20-150 ms by geography | Full catalogue | Provider | Most applications |
| Local / edge zone | 5-20 ms to metro | Compute/storage subset | Provider | Latency-sensitive metro workloads |
| 5G MEC (Wavelength-style) | Single-digit ms to device | Subset, carrier-attached | Provider + carrier | Mobile AR, industrial control |
| On-premises edge | LAN latency | What you install | Customer/vendor-managed rack | Factories, residency, disconnection |
| On device | Zero network | Tiny models/rules | Customer fleet | Filtering, offline, privacy |

Each step closer buys latency and autonomy and sells operational simplicity and unit economics.

## Failure modes & traps

- Edge-washing: placing workloads at the edge for a latency budget a regional deployment already meets, inheriting fleet operations for nothing.
- Control-plane dependence: edge sites that cannot schedule, authenticate, or rotate certificates without the region lose their autonomy story.
- Configuration drift across dozens of sites, so behaviour differs by warehouse and bugs do not reproduce centrally.
- Data sync design postponed: edge writes conflict on reconnect with no merge rule.
- Hardware lifecycle ignored: on-premises edge means spares, refresh cycles, and physical access procedures.
- Security surface multiplied: physically accessible edge nodes need encrypted storage, secure boot, and rapid revocation.

## Interview follow-ups

**Q: How do you decide if a workload needs edge placement?** A: Derive the network budget from the total latency target minus processing, convert to distance at roughly 100 km per millisecond round trip, and check bandwidth and residency constraints; if a region fits, stay regional.

**Q: What runs at the edge versus the region?** A: The latency- or bandwidth-bound slice, such as filtering, alerting, and local control; training, analytics, fleet management, and authoritative records stay regional.

**Q: How does state work across edge sites?** A: Partition or replicate asynchronously with explicit conflict rules; synchronous consensus across sites negates the latency benefit.

**Q: How do you operate 100 edge sites safely?** A: Signed versioned artifacts, staged rollout rings with automatic rollback, per-site health telemetry, and infrastructure defined as code per site class.

**Q: Edge versus CDN?** A: A CDN caches content near users; edge compute runs your logic near users or equipment. Many designs use both for different slices.

## Deep dive — derivations, edge cases and decision rules

### Latency budgets are percentiles, and queueing eats them

The distance derivation must be done at the percentile the SLO promises, with queueing included. Total latency decomposes as

$$T_{p99} = T_{\text{client}} + T_{\text{network}} + T_{\text{queue}} + T_{\text{service}}$$

and $T_{\text{queue}}$ is the treacherous term: for a server at utilisation $\rho$, mean waiting time scales as $\rho/(1-\rho)$ times service time, so moving from $\rho = 0.5$ to $\rho = 0.9$ multiplies queueing delay roughly ninefold. Edge sites, being small, run hotter and have less statistical multiplexing, so their queueing term is worse than a region's at the same average load — proximity buys network milliseconds and spends some back on queueing. Bandwidth placement has a cleaner test: shipping raw data costs $B \cdot c_e$ monthly for $B$ GB at egress price $c_e$, while edge filtering that retains fraction $f$ costs edge compute $C_{\text{edge}}$ plus $f B c_e$; filtering wins when $C_{\text{edge}} < (1-f) B c_e$. Fleet size enters linearly in operations cost but superlinearly in failure probability: with per-site monthly incident probability $q$, the chance at least one of $n$ sites is in incident is $1-(1-q)^n$, near-certain for large fleets, so per-site automation is a precondition, not a maturity goal.

### Second example: retail shelf cameras across 300 stores

Hypothetical: a retailer wants shelf-gap detection from $8$ cameras per store across $300$ stores, each camera streaming $4$ Mbps. Raw backhaul per store is $32$ Mbps sustained, about $10.4$ TB per month per store; at USD 0.02/GB blended transit and egress, that is roughly USD 208 per store monthly, USD 62k fleet-wide, before cloud inference. Edge inference on a small GPU per store costing USD 140/month amortised plus operations sends only gap events and thumbnails, $f \approx 0.004$, cutting transfer to under USD 1 per store. Edge wins on bandwidth alone: $140 < (1-0.004) \times 208 \approx 207$. Sensitivity: if camera bitrate drops to $1.5$ Mbps with better codecs, raw cost falls to about USD 78 per store and central inference wins unless latency or residency binds; if stores rise to $1{,}500$, fleet operations dominate — at $q = 2\%$ per site-month, expect about $30$ site incidents monthly, requiring automated rollback and spares logistics whose cost must enter $C_{\text{edge}}$. Latency, notably, never binds here: shelf gaps tolerate minutes, so this is a bandwidth placement masquerading as an edge-AI decision.

### Placement failure modes

Small edge clusters sized for average load saturate during the exact events they exist for, such as a store-wide promotion. Model or config rollout to hundreds of sites without rings turns a bad artifact into a fleet-wide outage within an hour. Edge state that is authoritative for inventory or safety diverges during WAN outages and needs a merge rule decided in advance. Physical security is weaker: stolen or tampered nodes must not yield credentials usable elsewhere. Time synchronisation and certificate renewal are recurring fleet incidents. Finally, unit compute cost at the edge is typically several times regional cost, so workloads placed there for fashion quietly tax every request.

### Decision rules

- If regional p99 latency meets the budget with $30\%$ headroom, then stay regional; edge complexity needs a binding constraint.
- If $C_{\text{edge}} \ge (1-f) B c_e$ and latency does not bind, then process centrally and revisit when bitrates or prices move.
- If edge utilisation would exceed $\rho = 0.7$ at peak, then add capacity or shed work to the region; queueing will erase the proximity gain.
- If fleet size exceeds $50$ sites, then require staged rollout rings with automatic rollback before further deployment.
- If edge writes can conflict with regional state, then define the merge rule and test a $72$-hour disconnection before launch.

### Sources

- [AWS Local Zones user guide](https://docs.aws.amazon.com/local-zones/latest/ug/what-is-aws-local-zones.html)
- [Microsoft Azure Extended Zones FAQ](https://learn.microsoft.com/en-us/azure/extended-zones/faq)

## Cheat sheet

- Fibre floor: about 100 km per ms round trip, optimistic.
- Prove the binding constraint: latency, bandwidth, residency, or disconnection.
- Move only the bound slice to the edge; keep authority and analytics regional.
- Async sync with conflict rules; no cross-site synchronous consensus.
- Fleet discipline, signed artifacts and staged rollout, is the real cost.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Google Cloud Documentation, Google Distributed Cloud (software only) for bare metal (formerly Anthos clusters on bare metal): https://docs.cloud.google.com/kubernetes-engine/distributed-cloud/bare-metal/docs
