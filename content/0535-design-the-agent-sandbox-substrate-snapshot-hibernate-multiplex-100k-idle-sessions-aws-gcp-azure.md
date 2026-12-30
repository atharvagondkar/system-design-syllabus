---
title: 'Design the agent sandbox substrate: snapshot, hibernate and multiplex 100k mostly-idle sessions — density, restore latency, migration and fencing on AWS, GCP and Azure'
group: 17 · Latest AI systems design
order: 535
---
# Design the agent sandbox substrate: snapshot, hibernate and multiplex 100k mostly-idle sessions — density, restore latency, migration and fencing on AWS, GCP and Azure

> Agent infrastructure architecture · System Design

## Definition

The **agent sandbox substrate** is the layer that hosts many stateful, mostly-idle agent sessions (**actors**) on a far smaller pool of execution slots (**workers**) by snapshotting idle actors — memory plus filesystem — to storage and restoring them onto any warm worker when the next turn arrives. It sits below logical checkpointing (serialised application state) and beside sandbox isolation (container vs gVisor vs microVM): isolation decides what an actor *cannot* touch, checkpointing decides what the application *remembers*, and the substrate decides how many sessions fit on how much hardware, how fast a sleeping session wakes, and what happens when ten thousand wake at once. Agent Substrate (Google-origin, CNCF Sandbox, Apache-2.0, GA on GKE) is the reference open implementation: actor/worker multiplexing on Kubernetes, gVisor or Cloud Hypervisor sandboxes, per-actor SPIFFE identity, egress gateway injecting credentials so actors hold no API keys. Managed equivalents sell pause/resume as an API (E2B, Daytona, Runloop/Baseten-class). This design builds on idle-fleet economics and capacity packing covered elsewhere in this syllabus; the new content is the physical lifecycle — snapshot, hibernate, restore, migrate, fence — with density and latency arithmetic.

> Evidence note: triggered by the seed post (Shubham Saboo, 2026-12-29, https://lnkd.in/p/dnzJcezb) and demo repo (100 agents/20 workers, documented, synthetic, capacity-only). Architecture and limits rest on primary documentation (Substrate, GKE, gVisor, E2B/Daytona/Modal/Fly). Vendor scale/latency numbers are labelled vendor claims; the 100k sizing is a labelled hypothetical.

## Intuition

A stateless service scales with requests; a stateful agent fleet scales with *registrations* unless you break the link between a session and a machine. Multiplexing breaks it by treating a session as data (a snapshot) plus a scheduling decision (which worker thaws it), instead of as a resident process. The design tension is then three-way: density wants aggressive hibernation and high oversubscription, wake latency wants snapshots small, cached, and close to workers, and correctness wants exactly one live copy of each actor, with identity and credentials re-bound on every move. Every substrate design is a point in that triangle, plus an honest answer for the burst.

## How it works / Formal framework

- **Control plane.** Actor registry (actor → snapshot location, version, lease/epoch, template, identity), scheduler (bind actor to worker transactionally — assignment committed before restore, so a crash mid-restore cannot double-run an actor), router/gateway (holds wake requests in a parking queue, injects credentials on egress, enforces per-actor policy), and lifecycle controller (idle detection is application policy; the runtime never auto-suspends in Substrate's documented model). Leases with epochs fence stale owners: a worker that loses its lease must stop serving the actor even if it still holds the memory image.
- **Data plane.** Workers are warm sandbox slots (gVisor `runsc` or microVM) pre-pulled with common images; snapshot store is tiered — node-local cache for hot snapshots, regional object storage for cold — with delta/copy-on-write layers so suspend writes dirty pages, not whole workspaces. Restore is lazy where possible (page-fault in on demand) with background prefetch of the predicted working set. Large workspaces belong on attachable volumes (Google documents Filestore for this) rather than inside the memory snapshot, remembering external volume contents are outside the snapshot's consistency point.
- **Density sizing.** $W \ge N \cdot a \cdot h$ for $N$ sessions, active fraction $a$, headroom $h$; oversubscription $N/W$; Little's law $L = \lambda T$ converts turn rate $\lambda$ and worker-holding time $T$ into mean concurrent actives. Size $W$ to a burst percentile of concurrent actives, not the mean, and state the overload behaviour (park, queue with deadline, then 503/shed) as part of the design.
- **Restore latency budget.** $t_{\text{wake}} = t_{\text{park}} + t_{\text{schedule}} + t_{\text{restore}} + t_{\text{rebind}}$, with $t_{\text{restore}} \ge S_{\text{eff}}/B_{\text{restore}}$ for cold snapshots. Budget each term: parking dominates under burst, restore dominates for large cold snapshots, rebind (identity, egress policy, DB/MCP reconnect) is the term demos omit. Report p50/p95/p99 by snapshot-size bucket and cache state.
- **Snapshot storage and churn.** Storage $= N \cdot S_{\text{eff}}$; cost $= N \cdot S_{\text{eff}} \cdot p_{\text{GB-month}}$ plus request/egress. Churn $=$ dirty bytes per suspend $\times$ suspends/day drives write bandwidth and cost; retention/TTL policy caps $N$'s growth. Snapshots contain secrets in memory — encrypt at rest, scope access per actor, and make deletion provable; keeping credentials out of the sandbox (gateway injection) shrinks what a snapshot leak exposes.
- **Migration and fencing.** Moving a live actor (host decommission, rebalancing) is suspend → transfer delta → restore elsewhere → fence old owner by epoch increment before the new copy serves traffic. Clone/fork from a snapshot (Tags, E2B/Daytona fork) duplicates RNG/IDs/tokens unless reseeded post-start. Async suspend risks losing the latest state if a node dies before upload; synchronous suspend trades turn-end latency for durability — choose per workload and say so.
- **Honesty labels.** Demo: 100 synthetic agents, 20 slots, 110/110 turns, 10/10 designed cross-worker handoffs, kind on one VM, capacity only. Design claim: Google documents tens-to-millions of concurrent agents and millions of suspended snapshots (vendor positioning). Vendor benchmark: Google's separate ~1M RL-sandbox report (burst run with ephemeral settings vs durable simulated run; 5,271 starts+resumes/sec and sub-second p95/p99 as vendor-reported) is not evidence about long-lived coding agents with big workspaces. "100% open source" fails end-to-end (proprietary model + cloud in the recorded run); Codex/Claude Code compatibility is a runtime property, untested in the fleet demo.

$$ W \ge N \cdot a \cdot h \qquad L = \lambda T \qquad \text{oversubscription} = \frac{N}{W} $$

$$ t_{\text{wake}} = t_{\text{park}} + t_{\text{schedule}} + \frac{S_{\text{eff}}}{B_{\text{restore}}} + t_{\text{rebind}} \qquad \text{storage} = N \cdot S_{\text{eff}} $$

## Diagram

```text
Clients -> Gateway/router (auth, parking queue, egress credential injection)
                |
        Control plane: registry + scheduler (lease/epoch fencing)
                |  bind actor->worker (commit before restore)
     +----------+-----------+-------------------+
     v                      v                   v
 Worker pool (warm      Snapshot store     Identity/policy
 gVisor/microVM slots)  cache -> object    (SPIFFE per actor,
     |                  storage, deltas)   egress allowlists)
     +-- suspend idle: memory+fs delta --> store, slot freed
     +-- wake: restore (lazy page-in) + rebind + reconnect
 Overload: park -> deadline -> 503 / shed; never double-run an actor
```

## Worked example

Documented demo (not hypothetical): 100 agents on 20 workers, $5{:}1$ oversubscription, 110/110 turns, 10/10 cross-worker resumes passing row-level checks — proves handoff correctness at small scale, nothing about density limits or latency under load.

Hypothetical design sizing (illustrative only): $N = 100{,}000$ sessions, each active 3 min/hour ($a = 0.05$), $\lambda \approx 27.8$ turns/s, $T = 180$s, $L \approx 5{,}000$ mean actives. Headroom $h = 1.5$ → $W = 7{,}500$ worker slots ($\approx 13{:}1$ oversubscription). At a hypothetical 32 slots per node (64 GiB usable, 2 GiB resident per active actor), that is $\approx 235$ nodes versus $\approx 3{,}125$ nodes resident-per-session. Snapshot storage at $S_{\text{eff}} = 0.5$ GB is 50 TB ($\approx \$1{,}000$/month at an illustrative $\$0.02$/GB-month, before requests/egress). Wake budget: cached snapshot restore $\approx$ 0.2–0.5s (vendor-claim territory, verify), cold 0.5 GB at 1 GB/s $\ge 0.5$s restore alone, cold 4 GB workspace $\ge 4$s — hence tiered cache plus volume attach for large workspaces. Burst: 10,000 simultaneous wakes against 7,500 slots parks 2,500 requests; at $\lambda_{\text{drain}}$ set by turn completions ($\approx 7{,}500/180 \approx 42$ slots/s freeing), the last parked request waits $\approx 60$s unless headroom, pre-warming on predicted triggers, or load-shedding intervenes — that queueing number, not the mean, is the design review.

## Failure modes

- **Double-run:** scheduler restores an actor on a second worker while the first still serves it; prevented by transactional bind + lease/epoch fencing, not by hope.
- **Thundering herd:** correlated wakes (workday start, deploy, retry storm) exhaust slots; parking queue becomes the outage — deadlines, jitter, admission control, honest 503s.
- **Restore tail:** cold, large snapshots over slow links; p99 wake measured in tens of seconds while p50 demos at 400ms.
- **Snapshot-store blast radius:** memory images with live secrets, weak per-actor access control, no retention/deletion proof.
- **Async-suspend data loss:** node death before upload; actor silently resumes stale.
- **Clone identity:** forked actors sharing seeds/IDs/tokens; duplicate external side effects.
- **Version skew:** snapshot restored into newer image/tools; old code runs or restore fails with no rootfs fallback.
- **Noisy neighbours:** memory-bandwidth/CPU contention among co-resident actives; density bought with tail latency.
- **External-state inconsistency:** volume/DB state outside the snapshot advances while the actor sleeps; wake must revalidate, not assume.

## Decision table

| Primitive | Preserves | Resume / scheduling | Documented limits |
|---|---|---|---|
| Filesystem snapshot | Files only | Fresh boot, services restart | Fly checkpoints overlay-only, destructive restore; Modal FS TTLs |
| Memory snapshot | Files + RAM + processes | Continue mid-execution, connections drop | E2B pause 503 mid-snapshot; Daytona VM-class only; Modal alpha/expiry/no GPU |
| Actor multiplexing | Memory + files + identity/egress, pooled workers | Restore on any warm worker, parking queue | Substrate: app-decided idle, connections/external volumes excluded, 503 past parking limit, self-hosted |
| Logical checkpoint | Serialised app state | New machine, replay/continue | Schema ownership, in-flight state lost, exactly-once external |

## Deployment — AWS / GCP / Azure

- **GCP:** the native path — Agent Substrate GA on GKE (Standard, documented 1.37+ for agent workloads), snapshots in Cloud Storage with node-local caching, Filestore volumes for large workspaces, SPIFFE-style workload identity and egress gateway per the Substrate model. Verify current GKE version/feature availability in primary docs before committing; density/latency figures remain vendor claims until load-tested on your snapshot sizes.
- **AWS:** no Substrate equivalent as a managed service in primary docs used here; build on EKS with gVisor/Firecracker-class sandboxes or buy pause/resume from a managed sandbox API, snapshots in S3 with instance-store/NVMe cache tier, IAM roles per actor via IRSA-style binding, egress through a credential-injecting proxy. Bedrock AgentCore-style session isolation is the managed comparison point; check whether its session model hibernates or merely isolates.
- **Azure:** AKS with Kata/microVM-class isolation or managed sandbox APIs; snapshots in Blob Storage with node cache, managed identity per actor, egress policy via Azure Firewall/proxy. As on AWS, the multiplexing control plane (registry, scheduler, fencing, parking) is yours to build or buy — budget for it explicitly.
- **All clouds:** keep snapshot storage regional to workers (restore bandwidth is the wake SLO), encrypt snapshots with per-tenant keys, load-test wake bursts at 2–3x mean actives, and contractually pin model/runtime version-change behaviour for snapshot compatibility.

## Sources

- Seed trigger: Shubham Saboo, 2026-12-29, https://lnkd.in/p/dnzJcezb ; demo repo https://github.com/Shubhamsaboo/awesome-llm-apps/tree/main/advanced_ai_agents/multi_agent_apps/agent_substrate_fleet (recorded, synthetic, capacity only; Helium mode billable; engineer collaboration author-asserted).
- Primary: Agent Substrate repo — multiplexing, gVisor/Cloud Hypervisor, SPIFFE, egress injection, vendor claims (<500ms resume, >500 activations/sec, 10x–30x oversubscription, ~250/8 demo). https://github.com/agent-substrate/substrate
- Primary: Google Cloud Blog 2026-11-05 (CNCF donation, 1.0/GA on GKE) https://cloud.google.com/blog/products/containers-kubernetes/open-infrastructure-for-autonomous-agents-comes-to-cncf ; GKE docs https://cloud.google.com/kubernetes-engine/ai-ml/about-agent-substrate ; architecture/limits https://docs.cloud.google.com/kubernetes-engine/docs/concepts/machine-learning/agent-workloads ; Filestore https://docs.cloud.google.com/filestore/docs/agent-substrate
- Primary: gVisor checkpoint/restore https://gvisor.dev/docs/user_guide/checkpoint_restore/
- Primary (vendor limits): E2B https://docs.e2b.dev/sandbox/persistence ; Daytona https://www.daytona.io/docs/en/persistence/ ; Modal https://modal.com/docs/guide/sandbox-snapshots ; Fly https://docs.fly.io/sprites/concepts/checkpoints
- Vendor benchmark, labelled: Google Cloud 2026-12-17 ~1M RL sandboxes, burst vs durable. https://www.linkedin.com/posts/google-cloud_today-were-expanding-open-source-agent-activity-7539390216684474368-H2Oi
- Cross-site companions: product economics in AI PM, https://atharvagondkar.github.io/ai-pm-syllabus/0523-idle-agent-multiplexing-economics-oversubscription-wake-latency-and-claim-diligence.html ; snapshot semantics in AI Engineering, https://atharvagondkar.github.io/ai-engineering-syllabus/0554-machine-snapshot-semantics-filesystem-vs-memory-vs-actor-multiplexing-what-breaks-on-resume.html
