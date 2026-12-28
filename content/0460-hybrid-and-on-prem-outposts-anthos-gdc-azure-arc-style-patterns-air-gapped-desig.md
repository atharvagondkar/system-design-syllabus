---
title: Hybrid and on-prem: Outposts/Google Distributed Cloud (GDC)/Azure Arc-style patterns, air-gapped design
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 460
---

## Definition

Hybrid cloud architecture runs parts of one system on premises and parts in a public cloud, with a designed boundary between them. The vendor patterns differ: AWS Outposts places AWS-managed racks in a customer facility, extending a region's APIs locally; Google Distributed Cloud (GDC, the successor line to Anthos) runs Google-managed Kubernetes-based infrastructure on customer or edge premises; Azure Arc projects management, policy, and governance onto servers and Kubernetes clusters outside Azure, while Azure Local runs Azure-consistent infrastructure on site. Air-gapped design is the extreme: no network path to the public internet or vendor control plane, so updates, telemetry, and support flow through controlled, often manual, channels.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |   Outposts/Google Distributed Cloud    |
           |  (GDC)/Azure Arc-style patterns, air-  |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

Hybrid exists because something cannot or should not move: data under a residency rule, a factory line that must keep running when the WAN drops, latency to physical equipment, or a mainframe whose replacement is a five-year programme. The design problem is deciding what crosses the boundary, how often, and what happens when the link between the halves fails. Every hybrid system is really two systems with a sometimes-unavailable network between them, and the honest architecture states which side is authoritative for each dataset and which functions degrade gracefully when disconnected.

## How it works / Formal theory

Classify placement drivers per component: latency to local equipment (often under 10 ms budgets), data residency or sovereignty, disconnected operation, legacy adjacency, and egress cost of moving bulk data to cloud compute. Then design the boundary: private connectivity (Direct Connect, Cloud Interconnect, ExpressRoute) or VPN, identity federation so one identity system governs both sides, and a management plane that can patch and observe the on-premises fleet.

Disconnected operation needs explicit budgets:

```text
local_autonomy_hours = min(credential_cache_ttl, licence_grace, local_storage / ingest_rate)
sync_backlog_bytes   = ingest_rate x outage_duration
catch_up_time        = backlog / (link_bandwidth - live_traffic_rate)
```

If a plant generates 50 GB per day and the link is down for three days, 150 GB must buffer locally and then drain without starving live traffic. Control-plane dependence is the subtle part: if the local cluster needs the cloud control plane to schedule pods, rotate certificates, or validate licences, autonomy is shorter than the marketing suggests. Air-gapped variants add signed update bundles carried in, allow-listed artifact registries mirrored inside, and telemetry exported as reviewed files rather than streams.

Data synchronisation patterns mirror distributed systems: event streaming with store-and-forward queues for telemetry, scheduled bulk replication for reference data, and single-writer rules for operational records so conflicts are rare by construction.

## Worked example

Hypothetical: a manufacturer runs vision inspection on factory lines. Cameras produce 2 TB of images per day per plant; sending all of it to cloud costs more in bandwidth than the inference is worth, and the line must stop a defective part within 100 ms. Design: GPU nodes on site run inference locally, only defect images and metadata (about 1% of volume, 20 GB per day) sync to cloud for model retraining and fleet analytics. Models are versioned artifacts pushed down weekly, with the previous version retained for rollback. If the WAN fails, inspection continues for at least 72 hours on cached credentials and local storage; sync resumes with store-and-forward. The cloud side never sits in the stop-the-line path.

## Comparisons & trade-offs

| Pattern | What runs on site | Control plane | Fits |
|---|---|---|---|
| AWS Outposts | AWS compute/storage rack | AWS region extends locally | AWS APIs with local latency/residency |
| Google Distributed Cloud | GKE-based clusters, Google-managed | Google, with disconnected options | Kubernetes estate, edge and regulated sites |
| Azure Arc | Your servers/clusters, Arc agents | Azure management/policy projection | Governing existing estate as Azure resources |
| Azure Local | Azure-consistent HCI stack | Azure-connected, local operation | VM and Arc-enabled services on site |
| Pure air-gapped | Fully self-contained stack | Local only, manual updates | Defence, critical infrastructure, strict sovereignty |

The trade-off is operational: vendor-managed racks reduce local toil but impose hardware and connectivity requirements; Arc-style projection keeps your hardware but leaves patching and capacity to you.

## Failure modes & traps

- WAN dependency in the critical path: a local process that blocks on a cloud API call fails exactly when the link does.
- Certificate and credential expiry during disconnection, bricking local services before storage fills.
- Split-brain configuration: changes made on both sides during an outage with no reconciliation rule.
- Update starvation in air-gapped sites: unpatched fleets drift months behind, and the eventual jump upgrade is the risky one.
- Underestimated sync backlog: catch-up traffic saturates the link and delays live operations after an outage.
- Treating the on-premises side as free: power, cooling, spares, physical security, and hands-on support are real line items.

## Interview follow-ups

**Q: Outposts versus Azure Arc, in one line each?** A: Outposts brings AWS hardware and APIs into your facility; Arc projects Azure management and policy onto infrastructure you already own.

**Q: How do you design for disconnected operation?** A: Budget autonomy hours from credential TTLs, licence grace, and local storage over ingest rate; keep the critical path local; store-and-forward the rest.

**Q: What crosses the hybrid boundary?** A: Prefer metadata, aggregates, and exceptions over bulk raw data; push models and configuration down as versioned artifacts with rollback.

**Q: How does air-gapping change operations?** A: Updates arrive as signed bundles through a controlled path, registries are mirrored inside, telemetry leaves as reviewed exports, and patch cadence becomes a planned risk decision.

**Q: Identity across both sides?** A: Federate to one identity provider, cache credentials locally within the autonomy budget, and ensure revocation propagates when connectivity returns.

## Deep dive — derivations, edge cases and decision rules

### Autonomy is a minimum of several clocks

Disconnected operation ends at whichever budget expires first, and each budget is computable. Storage autonomy is free space over ingest rate, $S/g$. Credential autonomy is the shortest token or certificate lifetime that cannot be renewed locally, $\tau_c$. Licence and support grace give $\tau_\ell$. Clock drift matters too: if local time drifts at $\delta$ seconds per day and authentication tolerates skew $\sigma$, autonomy from time alone is $\sigma/\delta$ days. Hence

$$T_{\text{autonomy}} = \min\!\left(\frac{S}{g},\ \tau_c,\ \tau_\ell,\ \frac{\sigma}{\delta}\right)$$

and engineering effort should go to the binding term only — buying disks when certificates expire first purchases nothing. Catch-up after reconnection is a second derivation: backlog $B = g \cdot T_{\text{outage}}$ drains at spare bandwidth $W - g_{\text{live}}$, so drain time $B/(W-g_{\text{live}})$ blows up as live traffic approaches link capacity; throttling sync to protect live traffic extends the window in which a second outage loses data, a trade-off to set deliberately. Update bundles for air-gapped sites obey similar arithmetic: patch lag risk grows with bundle interval, while each bundle import is an operational event with its own failure probability.

### Second example: a water-treatment site, sensitivity on ingest

Hypothetical: a treatment plant streams sensor data at $g = 9$ GB/day to cloud analytics, with $2$ TB usable local storage, certificates renewable only via cloud with $\tau_c = 30$ days, licence grace $\tau_\ell = 45$ days, and NTP loss causing drift $\delta = 4$ s/day against tolerance $\sigma = 300$ s. Storage autonomy is $2000/9 \approx 222$ days, time autonomy $75$ days, so $T_{\text{autonomy}} = 30$ days, set by certificates. Adding a local CA with $90$-day offline renewal moves the binding term to clock drift at $75$ days; a GPS time source then makes licence grace binding at $45$ days. Sensitivity: if a new sensor array raises ingest to $60$ GB/day, storage autonomy collapses to $33$ days and becomes co-binding, while a $10$-day outage creates $600$ GB backlog that drains over a $50$ Mbps link with $30$ Mbps live traffic at spare $20$ Mbps $\approx 2.5$ MB/s, taking about $67$ hours — during which analytics are stale and a second outage risks overflow. Edge filtering that cuts ingest to exception events at $5\%$ restores every margin at once, which is why filtering usually beats bigger disks.

### Hybrid edge cases

Vendor-managed racks still need local power, cooling and physical access procedures; a failed component waits on a site visit, not a ticket SLA alone. Management-plane projection (Arc-style) reports compliance centrally while remediation remains a local human task. Split configuration during disconnection needs a stated winner per setting, or reconnection becomes a merge conflict at fleet scale. Time synchronisation is a security dependency: skewed clocks break token validation and log correlation simultaneously. Spares and hardware refresh are capital planning that cloud budgets forget. Finally, data classified as local-only has a habit of appearing in cloud-side support bundles and crash reports unless those paths are explicitly filtered. Remote-access tooling for vendor support is another boundary crossing that needs session recording and time-boxed credentials, especially at sites whose whole justification is isolation. Test the disconnection story by actually pulling the link during a maintenance window, not by reading the design.

### Decision rules

- If required autonomy exceeds the minimum clock, then fix the binding term first; do not spend on non-binding budgets.
- If drain time after a plausible outage exceeds $24$ hours, then add edge filtering or link capacity before adding sensors.
- If certificates cannot be renewed offline, then autonomy claims must not exceed $\tau_c$ in any customer-facing document.
- If a site is air-gapped, then set bundle interval from patch-risk tolerance and rehearse import failure, not just success.
- If local hardware has no spares or refresh budget line, then the hybrid business case is incomplete; add it before approval.

### Sources

- [AWS Outposts user guide introduction](https://docs.aws.amazon.com/outposts/latest/userguide/what-is-outposts.html)
- [Microsoft Azure Arc overview](https://learn.microsoft.com/en-us/azure/azure-arc/overview)

## Cheat sheet

- Placement drivers: latency, residency, disconnection, legacy adjacency, egress cost.
- Autonomy hours = min(credential TTL, licence grace, storage/ingest).
- Keep stop-the-line paths local; sync exceptions and metadata, not bulk raw data.
- Outposts = AWS rack on site; GDC = Google-managed edge; Arc = Azure management projection.
- Air-gap cost is operational: updates, telemetry, and support become manual channels.

## Primary sources


- AWS Documentation, Well-Architected Framework pillars (six pillars): https://docs.aws.amazon.com/wellarchitected/latest/framework/workloads.html
- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Google Cloud Documentation, Google Distributed Cloud (software only) for bare metal (formerly Anthos clusters on bare metal): https://docs.cloud.google.com/kubernetes-engine/distributed-cloud/bare-metal/docs
