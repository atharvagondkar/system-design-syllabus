---
title: VPC/VNet design per cloud: subnets, NAT, private endpoints
group: 18 · Cloud deployment architecture: AWS · GCP · Azure
order: 433
---
# VPC/VNet design per cloud: subnets, NAT, private endpoints

> 18.2 Landing zones, identity & networking · Priority P0

## Definition

VPC/VNet design defines private network topology in cloud: address ranges, subnets across availability zones, routing, NAT and internet egress, and private endpoints to managed services. AWS VPC, GCP VPC and Azure VNet differ in scope — GCP VPCs are global with regional subnets; AWS VPCs and Azure VNets are regional — which reshapes multi-region and hub-and-spoke designs.

## Diagram

```text
+------------------+  +------------------+  +------------------+
|       AWS        |  |       GCP        |  |      Azure       |
+------------------+  +------------------+  +------------------+
         \                    |                    /
          \                   v                   /
           +--------------------------------------+
           |    subnets, NAT, private endpoints     |
           +--------------------------------------+
           | policy / identity / network / cost |
           +--------------------------------------+
```

## Intuition

IP addressing is the one decision that is painful to reverse: overlapping CIDRs block peering, mergers and hybrid connectivity for years. Design addressing like a scarce global resource, keep workloads private by default, and treat every internet path as an explicit, inspected decision.

## How it works

Baseline pattern: per environment/account, a VPC/VNet with public subnets (load balancers, NAT) and private subnets (workloads, data) across 3 AZs; route tables send internet egress via NAT gateways (AWS), Cloud NAT (GCP) or NAT Gateway/Azure Firewall (Azure); no inbound internet to workloads. IPv6 dual-stack where supported reduces NAT dependence and address pressure.

Address planning: allocate from a central IPAM (AWS IPAM, GCP IPAM features, Azure IPAM via Virtual Network Manager) with non-overlapping blocks per account/region/environment, sized for pod-IP networking if Kubernetes uses VPC-native addressing. A /16 per VPC with /20–/24 subnets is a common starting point; container platforms can consume thousands of IPs, so size subnets for pods, not nodes.

Private service access:
- **AWS PrivateLink**: interface endpoints (ENIs with private IPs) for AWS services and your own services; gateway endpoints for S3/DynamoDB. Endpoint policies restrict which buckets/APIs are reachable.
- **GCP Private Service Connect**: endpoints to Google APIs and producer services; Private Google Access for VMs without public IPs; VPC Service Controls perimeter around APIs.
- **Azure Private Link / Private Endpoints**: private IPs for PaaS services inside the VNet; Private DNS zones resolve service FQDNs to private addresses — DNS integration is where most private-endpoint designs break.

Hub-and-spoke: central hub VPC/VNet (Transit Gateway, Network Connectivity Center / VPC peering + Shared VPC, Virtual WAN / hub VNet) hosts firewalls, DNS, VPN/Direct Connect termination and shared services; spokes attach per workload. Egress inspection and centralised NAT reduce cost and give one place to enforce allowlists — at the price of hub throughput and blast radius, so design hub AZ redundancy and bandwidth headroom.

```
usable_ips(subnet) = 2^(32−prefix) − reserved (AWS 5, Azure 5, GCP 4 per subnet)
nat_cost ≈ hourly_per_gateway × AZs + GB_processed × per_GB_rate   (centralising NAT trades HA for cost)
```

## Worked example

Hypothetical: EKS platform, 3 AZs, up to 150 nodes × 110 pods max. Pod IPs needed ≈ 16,500 plus node/LB overhead → private subnets of /19 each (8,190 usable) per AZ from a /16 VPC, or enable prefix delegation to cut IP consumption. S3/DynamoDB via gateway endpoints (free, avoids NAT data charges); ECR, STS, Secrets Manager via interface endpoints so nodes need no internet path; egress to package registries through a central NAT + firewall allowlist in the hub. The design review catches the classic bug: endpoint private DNS enabled in the workload VPC but DNS resolution centralised in the hub without forwarding rules — services resolve to public IPs and traffic hairpins or fails.

## Comparisons & trade-offs

| Dimension | AWS VPC | GCP VPC | Azure VNet |
|---|---|---|---|
| Scope | Regional | Global, regional subnets | Regional |
| Private service access | PrivateLink, gateway endpoints | Private Service Connect, PGA | Private Link endpoints |
| Hub construct | Transit Gateway | NCC, Shared VPC | Virtual WAN, hub VNet |
| NAT | NAT Gateway per AZ | Cloud NAT (regional) | NAT Gateway / Azure Firewall |
| Firewalling | Security groups + NACLs, Network Firewall | Firewall rules, Cloud NGFW | NSGs, Azure Firewall |

## Failure modes & traps

Overlapping CIDRs discovered during peering or acquisition; subnets too small for Kubernetes pod IPs; single NAT gateway as AZ-failure chokepoint; private endpoints without private DNS; security groups/NSGs opened to 0.0.0.0/0 "temporarily"; egress uncontrolled so compromised workloads exfiltrate freely; IPv6 forgotten until address exhaustion; route table asymmetry breaking return traffic through firewalls.

## Interview follow-ups

**Q: How many subnets and what sizes?** A: Per AZ: public (LB/NAT), private-app, private-data; size from workload IP math including pods and endpoints, with headroom and IPAM governance.

**Q: Private-only workload still needs patches/packages.** A: Egress via hub proxy/firewall allowlist or internal artifact mirrors; never direct internet from data subnets.

**Q: Multi-region networking difference GCP vs AWS?** A: One global GCP VPC spans regions (subnets per region); AWS needs per-region VPCs joined by Transit Gateway peering / Cloud WAN — routing and CIDR planning differ accordingly.

**Q: Cost traps in VPC design?** A: NAT data processing, cross-AZ traffic, interface endpoint hourly charges per AZ, data transfer out — model them in the design, not after the bill.

**Q: Micro-segmentation approach?** A: Security groups/NSGs referencing groups not CIDRs, network policies in Kubernetes, identity-aware proxies for admin access; zero standing inbound rules.

## Deep dive — derivations, edge cases and decision rules

A second network design problem is a data platform whose workers call one external API aggressively, exposing NAT port exhaustion rather than subnet size. Each NAT gateway public IP offers $65{,}536$ ports per destination IP, protocol and destination port combination. If $2{,}000$ workers each open $40$ concurrent connections to the same API endpoint, demand is $80{,}000$ simultaneous port mappings, exceeding one NAT IP's capacity for that destination. Connections then fail intermittently with allocation errors that look like flaky upstream behaviour.

Port demand follows concurrency, which follows latency:

$$P=\lambda_{\text{conn}}\cdot T_{\text{hold}},\qquad N_{\text{NAT IPs}}=\left\lceil\frac{P}{65{,}536\cdot u_{\text{safe}}}\right\rceil$$

If workers open $500$ new connections/s and each mapping is held $180$ seconds including idle timeout, $P=90{,}000$, requiring two NAT IPs at a safe utilisation $u_{\text{safe}}=0.7$. Sensitivity is dominated by hold time: connection reuse through keep-alive pools can cut new-connection rate tenfold, collapsing port demand without buying addresses. Conversely, an API that closes connections aggressively forces churn and multiplies mappings. Private endpoints remove this traffic from NAT entirely for cloud services, which is a capacity argument for PrivateLink-style access beyond the security argument.

Address planning has a similar hidden multiplier with IPv6 transition and secondary CIDR ranges. A VPC allocated a $/16$ has $65{,}536$ addresses; three AZs with private subnets of $/19$ consume $24{,}576$, public and data subnets perhaps another $6{,}144$, leaving room to grow. But if Kubernetes pod networking, endpoint ENIs and a future second cluster each demand $/19$ blocks per AZ, the $/16$ exhausts in one expansion cycle. Adding secondary CIDR ranges later works only if they were reserved in IPAM and do not collide with on-premises or peered ranges; retrofitting overlapping space is where mergers stall.

Private DNS failure modes deserve a drill, not a diagram. If endpoint DNS zones are linked to the hub but not to a new spoke, workloads resolve public addresses, route via NAT, and either fail policy checks or silently bypass private access. DNS query volume also scales: $20{,}000$ pods each resolving service names every $30$ seconds generate about $667$ queries/s before retries, enough to matter for resolver endpoint sizing and for cache TTL decisions inside applications.

Rules: if NAT port utilisation toward one destination exceeds $60\%$, then add NAT IPs or enforce connection reuse. If a cloud service offers private endpoints, then route that traffic privately before scaling NAT. If forecast IP consumption exceeds $70\%$ of a VPC range within two years, then allocate larger or secondary ranges from IPAM now. If a new spoke is created, then verify private DNS resolution from inside it before workloads deploy. If egress destinations are few and known, then allowlist them at the firewall rather than permitting general internet access.

Egress cost modelling belongs in the same review. If workers send $30$ TB/month through NAT to external APIs, per-GB NAT processing charges can exceed the hourly gateway cost by an order of magnitude, and private endpoints or VPC peering to the provider may be cheaper as well as safer. Conversely, centralising egress through a hub firewall adds cross-AZ traffic charges on every gigabyte. Model three paths — local NAT per AZ, centralised hub egress, private endpoints where available — with real traffic volumes per destination. The cheapest topology on a diagram is often the most expensive once data-processing charges are multiplied by actual flows.

Flow logs close the loop on these calculations. Sampling NAT and VPC flow records by destination reveals which external endpoints consume ports and egress budget, often surprising teams who assumed traffic was mostly internal. Review top destinations monthly, because a new SaaS integration or telemetry exporter can change egress economics overnight. When a destination grows beyond a threshold, evaluate private connectivity or peering for that single flow rather than redesigning the whole network; targeted fixes beat wholesale topology changes.

### Sources
- [What is Amazon VPC](https://docs.aws.amazon.com/vpc/latest/userguide/what-is-amazon-vpc.html)
- [Google Cloud VPC overview](https://cloud.google.com/vpc/docs/vpc)

## Cheat sheet

- GCP VPC global; AWS/Azure regional. IPAM-governed, non-overlapping CIDRs.
- Private subnets for workloads; NAT/firewall egress only; no inbound internet.
- PrivateLink ≈ Private Service Connect ≈ Private Link — plus private DNS, always.
- Size subnets for pod IPs; reserve endpoint IPs.
- Hub-and-spoke for inspection/DNS/egress, engineered for AZ failure.

## Primary sources


- AWS Documentation, What Is AWS Control Tower? (landing zone, controls, Account Factory): https://docs.aws.amazon.com/controltower/latest/userguide/what-is-control-tower.html
- Google Cloud Documentation, Landing zone design in Google Cloud: https://cloud.google.com/architecture/landing-zones
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
