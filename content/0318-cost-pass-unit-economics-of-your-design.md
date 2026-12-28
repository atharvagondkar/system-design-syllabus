---
title: Cost pass: unit economics of your design
group: 16 · Case playbooks & pattern recognition
order: 318
---
# Cost pass: unit economics of your design

## Definition
A cost pass computes unit economics for a design: cost per request, per user per month, per GB stored or delivered, and how those units scale with growth. It covers compute, storage, egress, third-party APIs, and operational overhead, then identifies the dominant cost driver and the levers that move it — caching, tiering, compression, batching, spot capacity, architecture changes. A design that is technically elegant but costs more per user than revenue per user is a failed design.

## Intuition
Cloud bills are architecture diagrams rendered in currency. Egress fees punish chatty cross-region designs; per-request pricing punishes polling; always-on fleets punish spiky workloads that serverless or autoscaling would smooth. The cost pass simply reads the diagram with prices attached and asks which box's bill grows fastest, and whether the business metric grows with it.

## Diagram

```
[Units x price: compute, storage, egress, APIs] --> [Monthly cost]
        / MAU or per 1k requests = unit economics; cut dominant term
```

## How it works / Formal theory
Build the model bottom-up from estimation quantities:

```
monthly cost = Σ (units_i × price_i)  for compute, storage, egress, requests, APIs
unit cost = monthly cost / MAU  (or per 1k requests, per GB delivered)
compute: instance-hours × rate; utilisation matters (50% idle = 2x unit cost)
storage: GB-month × tier price × replication; requests and retrieval fees on cold tiers
egress: GB out × per-GB price (often $0.05-0.09/GB list; CDN cheaper per GB)
managed services: per-request/per-unit pricing vs self-hosted TCO incl. on-call
```

Rules of magnitude: object storage ~$0.02/GB-month standard tier, cold tiers far cheaper with retrieval fees; CDN egress often $0.02-0.05/GB at scale versus higher origin egress; a mid-size VM is tens of dollars/month, a large GPU instance dollars per hour. Levers ranked by typical impact: cache/CDN offload (avoid origin compute and egress), data tiering and retention cuts, compression and format choice (columnar, delta), right-sizing and autoscaling to demand, spot/preemptible for fault-tolerant batch, reserved/committed discounts for steady baseload (often 30-60% off on-demand), and algorithmic changes (precompute vs compute-on-read, approximate vs exact). Build-vs-buy uses total cost including engineering and on-call, not instance price alone.

Sensitivity: identify which input (traffic, retention, payload size, third-party price) the total is most elastic to, and design guardrails — quotas, budgets, alerts — around it. Cost anomalies (a retry storm, a scraping bot, a logging explosion) are an operational failure mode with budget alerts as detection.

## Worked example
Hypothetical video feature: 10M views/day, average 8 minutes at 2.5 Mbps ≈ 150 MB/view → 1.5 PB/day egress. At $0.05/GB that is roughly $75k/day — the dominant cost by far. Levers: CDN with 95% hit ratio at negotiated $0.02/GB cuts delivery to about $30k/day; adaptive bitrate ladder starting lower and per-title encoding trim average bitrate 20%; AV1 for popular titles saves another ~30% bytes at higher encode cost, applied only where views justify it. Storage: 1M hours of video in three renditions ≈ 3 PB; standard object tier ≈ $60k/month, tiering cold 80% to archive cuts most of it. Unit cost lands near $0.003/view against hypothetical ad revenue $0.01/view — viable, with egress named as the metric to watch.

## Comparisons & trade-offs
| Lever | Saves | Costs/risks | Applies when |
|---|---|---|---|
| CDN/cache offload | egress, origin compute | staleness, invalidation | read-heavy, cacheable |
| Storage tiering/retention | GB-month | retrieval latency/fees | cold data dominates |
| Compression/codec upgrade | bytes everywhere | CPU, encode time | media, logs, backups |
| Autoscaling/serverless | idle capacity | cold starts, per-request price | spiky/low utilisation |
| Spot capacity | 60-90% compute | preemption handling | batch, fault-tolerant |
| Reserved/commit discounts | 30-60% baseload | commitment risk | steady predictable load |
| Precompute vs on-read | repeated compute | storage, staleness | read:write ratio high |
| Self-host vs managed | unit price at scale | on-call, upgrades | large steady workloads |

## Failure modes & traps
Estimating compute and forgetting egress, requests, and third-party per-call pricing — often the real bill. Sizing for peak with always-on fleet at 20% average utilisation. Retention "forever" by default on logs and backups. Cross-region replication and chatty service calls multiplying transfer fees. No per-tenant cost attribution, so one abusive or heavy tenant is subsidised invisibly. Optimising pennies (instance family) while the architecture sends 10× necessary bytes. Finally, cost work done once at design time with no budget alerts, so regressions arrive as invoice surprises.

## Interview follow-ups
**Q: What dominates cost in your design?** A: Name the driver with arithmetic (egress, GPU hours, storage), its share of total, and the lever that moves it.
**Q: Serverless or containers?** A: Compare utilisation profile: spiky/low volume favours per-request pricing; steady high throughput favours provisioned capacity.
**Q: Cut the bill 30% without hurting SLOs?** A: Cache offload, tiering/retention, right-sizing, spot for batch, committed discounts — ordered by measured share.
**Q: Multi-region cost impact?** A: Replication transfer, duplicated fleets, egress; justify with latency/availability requirements per tier.
**Q: How do you prevent cost incidents?** A: Budgets and anomaly alerts, quotas per tenant/endpoint, rate limits on expensive paths, load shedding.

## Deep dive — derivations, edge cases and decision rules

Unit economics should expose the break-even point of an optimisation, not just rank line items. For a cache in front of an expensive model or database call, let $c_m$ be miss cost, $c_h$ hit cost, $F$ fixed monthly cache cost, $Q$ monthly requests, and $h$ hit ratio. Monthly saving is

$$S=Q\left[h(c_m-c_h)\right]-F,\qquad h^*=\frac{F}{Q(c_m-c_h)}$$

where $h^*$ is the minimum hit ratio that pays. This derivation separates traffic scale from cache quality: doubling $Q$ halves the required hit ratio, while a small difference between hit and miss cost makes caching theatre. The same form applies to precomputation, with storage and refresh replacing $F$, and to reserved capacity, where utilisation replaces hit ratio. Always state whether engineering time and incident risk sit inside $F$; excluding them systematically favours self-hosted complexity.

Consider a hypothetical internal support assistant answering $2.4$ million questions monthly. An uncached retrieval-plus-model answer costs USD $0.018$ in variable infrastructure and API charges; a semantic-cache hit costs USD $0.0015$. The cache cluster, evaluation, and extra operations cost USD $6{,}000$ per month. Break-even is $6{,}000/[2.4\times10^6(0.018-0.0015)]\approx15.2\%$. At a measured $38\%$ hit ratio, gross variable saving is about USD $15{,}048$, leaving roughly USD $9{,}048$ monthly after fixed cost, or USD $0.0038$ per question. Sensitivity cuts both ways: if model prices fall $40\%$ while hit cost stays fixed, $c_m$ becomes USD $0.0108$ and break-even rises to $26.9\%$, still viable but much less compelling. If traffic halves during a product migration, break-even doubles to about $30\%$ and the same cache is marginal. Quality is a hidden price too: a stale cached policy answer that creates one avoidable escalation per $20{,}000$ hits can erase the saving, so hit rate must be reported beside wrong-answer rate.

Edge cases include cache keys that accidentally include timestamps, personalised answers leaking across tenants, and invalidation storms after a policy update. Spot capacity can look cheap until checkpointing and rework consume the discount. Egress estimates fail when retries, cross-zone replication, or observability exports exceed user traffic. Per-tenant averages conceal a whale whose custom retention or model choice drives marginal cost, while free-tier abuse can turn a variable-cost feature into an unbounded liability. Currency, tax, committed-use expiry, and provider price changes also belong in sensitivity ranges for annual decisions.

Apply decision rules tied to measured shares. If the dominant term is under $20\%$ of unit cost, then stop micro-optimising it and look for a product or architecture change. If utilisation is below the break-even implied by a commitment discount, then stay elastic even when the hourly rate looks worse. If a cache's hit ratio is within five points of $h^*$, then require quality and invalidation evidence before expanding it. If one tenant's marginal cost exceeds its price for two billing cycles, then reprice, quota, or isolate that workload. If forecast error can breach budget before the next review, then add per-endpoint quotas and anomaly alerts at design time.

Validate the model against invoices and product telemetry monthly, then decompose variance into price, volume, mix, and efficiency effects. If the support assistant's cost per question rises, determine whether traffic grew, cache hit ratio fell, model mix shifted to a pricier tier, or answers lengthened. Each cause has a different owner and remedy. A compact sensitivity table helps: at hit ratios of $20\%$, $38\%$, and $55\%$, monthly net saving in the example is roughly USD $1{,}920$, USD $9{,}048$, and USD $15{,}768$ using the stated prices. That spread argues for investing in cache-key quality and invalidation before negotiating a small model discount. Include the cost of evaluation and incident review in $F$, because a cache that needs weekly manual purging is not the same product as one with reliable invalidation. Finally, express the result in a unit the business already manages, such as cost per resolved ticket, so a cheaper answer that creates repeat contacts is exposed.

### Sources
- [AWS cost optimisation](https://docs.aws.amazon.com/wellarchitected/latest/cost-optimization-pillar/welcome.html)
- [Google Cloud cost framework](https://cloud.google.com/architecture/framework/cost-optimization)

## Cheat sheet
- Unit cost = monthly total / MAU or per 1k requests; compare with revenue per unit.
- Egress and third-party per-call fees are the usual hidden dominators.
- Object ~$0.02/GB-month; CDN egress cheaper than origin; idle capacity doubles unit cost.
- Levers: cache, tier, compress, autoscale, spot, commitments — by measured share.
- Budget alerts and quotas are part of the design, not finance afterthoughts.
