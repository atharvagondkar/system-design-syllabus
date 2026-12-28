---
title: Hybrid connectivity: Direct Connect vs Cloud Interconnect vs ExpressRoute, VPN fallbacks
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 434
---
# Hybrid connectivity: Direct Connect vs Cloud Interconnect vs ExpressRoute, VPN fallbacks

> 18.2 Landing zones, identity & networking · Priority P1

## Definition

Hybrid connectivity links on-premises networks to cloud with dedicated circuits — AWS Direct Connect, GCP Cloud Interconnect (Dedicated/Partner), Azure ExpressRoute — backed by IPsec VPN for resilience or smaller sites. The design variables are bandwidth, latency determinism, redundancy across facilities, and how routing (BGP) fails over.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |  Direct Connect vs Cloud Interconnect  |
           |     vs ExpressRoute, VPN fallbacks     |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

The internet is a fine backup and a poor primary for latency-sensitive, high-volume or regulated traffic. Dedicated circuits buy predictable performance and private addressing; they do not buy encryption by default or immunity from a single facility failure — both must be designed explicitly.

## How it works

Building blocks:
- **AWS Direct Connect**: dedicated (1/10/100 Gbps) or hosted connections via partners; virtual interfaces — private VIF to VPCs via Direct Connect Gateway, transit VIF to Transit Gateway, public VIF to AWS public endpoints. MACsec available on dedicated links at supported locations; IPsec over Direct Connect for encryption where required.
- **GCP Cloud Interconnect**: Dedicated (10/100 Gbps) or Partner Interconnect; VLAN attachments to Cloud Routers with BGP; Cross-Cloud Interconnect links GCP to AWS/Azure/Oracle directly. MACsec for Dedicated Interconnect; HA VPN (99.99% SLA with dual tunnels/interfaces) as backup or primary for smaller bandwidth.
- **Azure ExpressRoute**: circuits via providers, peering types (private, Microsoft), ExpressRoute Direct for 10/100 Gbps and MACsec; Global Reach links on-prem sites through Microsoft's backbone; VPN gateway as backup with BGP failover.

Resilience design: two circuits in different facilities/edge locations, diverse carrier paths where possible, BGP with BFD for fast detection, AS-path/local-pref tuning so primary/backup behaviour is deterministic and tested. Single circuit + VPN backup is the common mid-tier; dual active circuits with ECMP for bandwidth aggregation where the cloud side supports it.

Routing and addressing: private ASN allocation, route summarisation to stay under cloud route limits, no overlapping CIDRs between on-prem and cloud (the hybrid design killer), DNS forwarding both ways with conditional rules, and MTU alignment (jumbo frames where supported end-to-end, else MSS clamping to avoid silent black holes).

```
failover_time ≈ BFD_detection (sub-second to seconds) + BGP_convergence + application_reconnect
bandwidth_headroom: size circuits for p95 + failover_absorption, i.e. one circuit must carry critical traffic alone
```

Encryption posture: dedicated circuits are private but not encrypted; regulated traffic often still runs IPsec or MACsec, accepting throughput/MTU overhead. State the threat model explicitly — carrier trust vs compliance checkbox vs genuine interception risk.

Operational ownership must be explicit: who calls the carrier at 2 a.m., where demarcation points sit, and what telemetry (interface errors, BGP session state, light levels on fibre) is monitored on both sides. Circuit provisioning lead times run weeks to months, so hybrid capacity belongs on the programme plan beside data-centre exits, not after them. Keep a documented degraded mode: which workloads shed, queue or run locally when only VPN bandwidth remains, agreed with the business before the first real failure chooses for you.

## Worked example

Hypothetical: headquarters + plant systems replicate 4 TB/night to cloud analytics and run latency-sensitive MES queries against cloud-hosted services. Sustained replication window 6 hours → 4 TB × 8 / 21,600 s ≈ 1.5 Gbps average, peaks 3 Gbps. Design: dual 10 Gbps circuits in separate facilities (headroom for growth + failover), BGP primary/backup with BFD, IPsec not required after threat-model review but MACsec enabled, VPN 1 Gbps as third path for management traffic only. Failover test quarterly: withdraw primary BGP session in a maintenance window and measure application behaviour — untested failover is a hypothesis, not resilience.

## Comparisons & trade-offs

| Dimension | Direct Connect | Cloud Interconnect | ExpressRoute |
|---|---|---|---|
| Speeds | 1–100 Gbps | 10/100 Gbps dedicated; partner lower | Up to 100 Gbps (Direct) |
| Cloud-side construct | DX Gateway / Transit Gateway | Cloud Router VLAN attachments | ExpressRoute Gateway / Virtual WAN |
| Encryption options | MACsec, IPsec overlay | MACsec, HA VPN overlay | MACsec (Direct), IPsec overlay |
| Cross-cloud | Via partners/carriers | Cross-Cloud Interconnect native | Via providers |
| VPN backup SLA | Site-to-Site VPN | HA VPN 99.99% | VPN Gateway active-active |

## Failure modes & traps

Both circuits in the same facility/carrier duct; BGP route limits exceeded by chatty on-prem summarisation failures; overlapping CIDRs forcing NAT hacks; MTU black holes passing ping but dropping large packets; DNS still resolving to on-prem during cloud failover; failover never tested under load; bandwidth sized for average, saturated at month-end peaks; assuming dedicated means encrypted for compliance sign-off.

## Interview follow-ups

**Q: VPN-only acceptable when?** A: Low bandwidth (<1–2 Gbps), tolerant latency, small sites, or as backup; HA VPN designs reach four-nines SLA on GCP/Azure/AWS with dual tunnels.

**Q: Active-active vs active-passive circuits?** A: Active-active for bandwidth and smoother failure, with careful BGP/ECMP and stateful firewall symmetry; active-passive simpler to reason about and test.

**Q: Cloud-to-cloud connectivity?** A: Cross-Cloud Interconnect (GCP), carrier/partner fabrics, or IPsec over internet for modest needs; watch egress pricing on the sending cloud.

**Q: Latency budget check?** A: Measure facility-to-region RTT (speed of light ≈ 1 ms per 100 km fibre round trip roughly 2×), place latency-sensitive tiers accordingly.

**Q: Cost model?** A: Port hours + cross-connect/carrier fees + data transfer (often reduced/waived on dedicated circuits vs internet egress) — compare against VPN + egress at real volumes.

## Deep dive — derivations, edge cases and decision rules

Take a second hybrid case: a logistics firm whose warehouse scanners depend on a cloud inventory service, with a round-trip latency budget of $35$ ms and a nightly replication of $1.2$ TB from warehouse systems. Distance sets a floor no carrier can negotiate away. Light in fibre travels roughly $200$ km/ms, so a warehouse $1{,}500$ km from the cloud region has a propagation round trip near $15$ ms before routing, encryption and application time. If measured RTT is $48$ ms, the problem is geography or path indirectness, not bandwidth; a bigger circuit will not fix scanner timeouts.

Replication sizing uses the window arithmetic with catch-up after failure:

$$B_{\text{required}}=\frac{V\cdot 8}{T_{\text{window}}},\qquad T_{\text{catch-up}}=\frac{V_{\text{backlog}}\cdot 8}{B_{\text{available}}-B_{\text{live}}}$$

Moving $1.2$ TB in $4$ hours needs $0.67$ Gbps average; allowing $2\times$ peaks suggests $1.5$ Gbps of usable capacity. If the primary circuit fails for $6$ hours and backlog grows to $1.8$ TB while live replication continues at $0.5$ Gbps on a restored $2$ Gbps path, catch-up takes $1.8\times8/(2-0.5)=9{,}600$ seconds, about $2.7$ hours. Sensitivity is sharp near saturation: if live load is $1.8$ Gbps on that same $2$ Gbps path, catch-up stretches to $20$ hours and the next nightly cycle collides with recovery. Headroom is therefore recovery time, not luxury.

Failover behaviour under BGP deserves measurement. BFD may detect failure in under a second, but route convergence, firewall state synchronisation and application reconnect storms determine user-visible recovery. If $4{,}000$ scanners reconnect simultaneously and each performs a TLS handshake plus session resync of $200$ KB, that is $800$ MB of synchronisation traffic arriving in seconds, enough to saturate a $1$ Gbps VPN backup path for over a minute while also competing with replication. Staggered reconnect with jitter, session resumption and prioritising interactive traffic over replication on the backup path are design requirements, not tuning details.

Encryption overhead is quantifiable too. IPsec encapsulation adds roughly $50$–$80$ bytes per packet; for small $200$-byte scanner messages that is $25$–$40\%$ overhead and can push packets across MTU boundaries, causing fragmentation that masquerades as random loss. MACsec at layer two has smaller overhead but requires supported hardware on both ends and does not protect beyond the circuit endpoints.

Rules: if propagation RTT alone exceeds half the latency budget, then move the service closer or cache at the warehouse edge. If catch-up time after a plausible outage exceeds the next business cycle, then add bandwidth or shed replication classes. If backup VPN capacity is under $25\%$ of primary, then predefine which traffic classes are dropped during failover. If small-packet traffic dominates, then measure encryption overhead and MTU behaviour before choosing IPsec over MACsec. If failover has not been tested under load in the last quarter, then treat resilience claims as unproven.

Circuit diversity must be verified physically, not assumed from invoices. Two circuits from different carriers may share the same duct into the building, the same bridge crossing, or the same provider point of presence, creating a common failure that redundancy diagrams hide. Request carrier path disclosures, diverse building entry points and separate cloud edge locations, then test by withdrawing each circuit in turn during a maintenance window. Record application-level outcomes — scanner latency, replication lag, voice quality — rather than only BGP session state. A failover that restores routing but breaches latency budgets is a partial failure the business will experience as an outage.

Operational runbooks should name degraded-mode decisions in advance: which warehouses switch to local queueing, which replication streams pause, and who may authorise shedding traffic classes. Without pre-agreed priorities, engineers improvise under pressure and interactive traffic competes with bulk replication on the surviving path. Tie those decisions to measured thresholds, such as backup-path utilisation above $80\%$ for ten minutes, so automation can enforce them. Review the runbook after every real failover and update thresholds from observed behaviour rather than original estimates.

### Sources
- [What is AWS Direct Connect](https://docs.aws.amazon.com/directconnect/latest/UserGuide/Welcome.html)
- [Azure ExpressRoute introduction](https://learn.microsoft.com/en-us/azure/expressroute/expressroute-introduction)

## Cheat sheet

- Direct Connect ≈ Cloud Interconnect ≈ ExpressRoute; VPN is backup or small-site primary.
- Two facilities, diverse carriers, BGP+BFD, tested failover.
- Private ≠ encrypted: MACsec/IPsec decision stated explicitly.
- Non-overlapping CIDRs, summarised routes, MTU aligned.
- Size for failover absorption, not just average load.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
