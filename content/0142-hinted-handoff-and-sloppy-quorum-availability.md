---
title: Hinted handoff and sloppy quorum availability
group: 6 · Distributed systems theory
order: 142
---
# Hinted handoff and sloppy quorum availability

> 6.2 Consensus & coordination · Priority P2

## Definition

Hinted handoff and sloppy quorums are availability mechanisms from Dynamo-style stores. When a replica responsible for a write is down, another node accepts the write with a **hint** recording the intended recipient, delivering it when that replica recovers. A **sloppy quorum** counts such stand-in nodes toward W (and reads may consult them), so writes succeed as long as W nodes in the preference list are reachable, even if the designated replicas are not. The cost: quorum intersection guarantees weaken — a read quorum may miss a write sitting on a hint holder outside the read set.

## Intuition

Strict quorums refuse writes when designated replicas are down, even though plenty of other nodes could store the data temporarily. Hinted handoff chooses availability: park the write nearby with a note saying where it belongs, and deliver it later. For shopping-cart-style workloads, accepting the write somewhere beats rejecting the customer's action. The trade is explicit: temporary inconsistency and a window where durability depends on the hint holder surviving until delivery.

## Diagram

```text
Write to N=3 replicas; C unreachable
Coordinator --> stand-in node D stores value + hint "for C"
C returns --> D hands off hinted writes, deletes hint
Sloppy quorum: W acks from any W nodes; availability up, read
intersection weaker until handoff + repair converge.
```

## How it works / Formal theory

Preference list: for each key, N designated replicas plus stand-ins. Write path: coordinator sends to the N replicas; unreachable ones are substituted by the next healthy nodes, which store the value plus a hint (target replica, timestamp). On recovery, hint holders replay hints to the returned replica and delete them. Cassandra stores hints locally with a configurable window (default max_hint_window 3 hours); writes beyond that window rely on repair.

```
Strict quorum:  W of the N designated replicas must ack, else write fails
Sloppy quorum:  W of preference list (designated + stand-ins) ack, write succeeds
Consequence: R+W>N no longer guarantees intersection with the write set
  -> read may miss newest write until handoff/repair completes
Durability window: hint holder crash before delivery + designated replica data loss
  -> write can be lost despite W acks
```

Read path may also consult hint holders in some implementations, partially restoring freshness at latency cost.

## Worked example (hypothetical)

Hypothetical: N=3, W=2, one designated replica down for 30 minutes during a deploy. Strict quorum still succeeds (2 of 3 designated available); when a second replica fails, strict writes fail entirely. Sloppy quorum substitutes stand-in nodes and keeps accepting writes at, say, 5,000/sec for 30 minutes: 9M hinted writes accumulate across stand-ins. Reads at R=2 from designated replicas may miss recent writes still parked as hints, so some users see stale carts until handoff drains after recovery — draining 9M hints takes minutes to hours depending on throttling. If a hint holder crashes before delivery and the designated replicas never received those writes, acknowledged writes are lost. The design accepts that risk window in exchange for write availability during double failures.

## Comparisons & trade-offs

| Aspect | Strict quorum | Sloppy quorum + hinted handoff |
| --- | --- | --- |
| Write availability | Fails when designated replicas insufficient | Succeeds via stand-ins |
| Read freshness | R+W>N intersection holds | Intersection broken until handoff/repair |
| Durability | W designated copies | Copies may sit on transient hint holders |
| Recovery | Repair on rejoin | Hint replay plus repair |
| Fits | Correctness-leaning quorum stores | Dynamo-style availability-first stores |

## Failure modes & traps

- Hint accumulation overwhelming stand-in nodes' disk during long outages; hint window caps exist for this reason.
- Believing W acknowledgements under sloppy quorum equal W designated copies for durability calculations.
- Read-your-writes violations while writes sit in hints outside the read set.
- Hint replay storms on node recovery competing with foreground traffic.
- Forgetting anti-entropy repair is still required; hints expire and holders die.

## Interview follow-ups

**Q: What guarantee does sloppy quorum sacrifice?** A: Quorum intersection: R+W>N no longer ensures reads see the latest write until handoff and repair complete.

**Q: Hinted handoff vs read repair vs anti-entropy?** A: Hints cover short outages proactively; read repair heals on reads; anti-entropy systematically bounds remaining divergence.

**Q: When disable sloppy quorums?** A: When read freshness/durability guarantees matter more than write availability during replica failures.

**Q: What limits hint windows?** A: Disk on hint holders and staleness risk; beyond the window, repair must reconcile divergence.

**Q: Dynamo's rationale?** A: Shopping carts must accept writes during failures; availability and partition tolerance outweighed strict quorum consistency.

Operationally, hint metrics — hints stored, hint delivery lag, hints dropped after window expiry — are leading indicators of divergence risk and belong on the same dashboard as replica lag. Alerting on hint accumulation during deploys catches the case where a rolling restart plus an unrelated failure pushes the cluster into sloppy-quorum dependence longer than intended. Capacity planning must include hint storage headroom on every node, since stand-ins are chosen dynamically and any node may accumulate hints for a popular range. Availability mechanisms that consume unbounded disk convert one failure mode into another.

Testing sloppy-quorum behaviour requires failure drills: kill designated replicas under load, verify writes continue, measure read staleness during the window, and confirm hint drain and repair restore strict guarantees afterwards. Without drills, the first real double failure is also the first test of hint capacity and drain rate.

## Deep dive — derivations, edge cases and decision rules

Sloppy quorum availability can be derived rather than asserted. Let each node be independently reachable with probability $p$. A strict write with $N = 3$, $W = 2$ succeeds when at least two of the three designated replicas are up: $P_{\text{strict}} = 3p^2(1-p) + p^3$. A sloppy write that may use any two of a preference list of, say, five nodes succeeds with probability $\sum_{k=2}^{5} \binom{5}{k} p^k (1-p)^{5-k}$, which is much closer to one. The freshness cost is equally computable. If a write landed on one designated replica plus one stand-in, and a later read contacts $R = 2$ of the three designated replicas, the probability the read set includes the designated copy is $2/3$; one read in three misses the newest value until handoff or repair lands. Generalising, the stale-read probability is the hypergeometric chance that the read set avoids every designated replica that received the write:

$$
P_{\text{stale}} \;=\; \frac{\binom{N - a}{R}}{\binom{N}{R}}, \qquad a = \text{designated replicas holding the write}
$$

With $a = 1$, $N = 3$, $R = 2$ this gives $1/3$; with $a = 2$ it gives $0$, which is why sloppy quorum only breaks freshness when fewer than $R + W - N$ designated replicas actually received the write. Hint volume is the third quantity: hints accumulate at rate $\lambda_h$ for the outage duration $T$, so stored hint bytes are $\lambda_h T s$ for mutation size $s$, and drain time after recovery is that volume divided by the hint replay throttle.

Second worked example (hypothetical): node availability $p = 0.98$ per node during a bad deploy week, $N = 3$, $W = 2$, $R = 2$. Strict write availability is $3(0.98)^2(0.02) + (0.98)^3 \approx 0.9988$, i.e. about 1.2 failed writes per thousand. Extending the preference list to five nodes pushes sloppy availability to roughly $0.999999$, five nines of write acceptance. Now sensitivity: at $p = 0.90$ (a zone event), strict availability falls to $0.972$ while sloppy over five nodes stays near $0.9995$ — the gap widens exactly when failures correlate, which is also when the independence assumption behind both numbers is least trustworthy. Meanwhile, if the cluster takes 20,000 writes/sec, 30% of them generating hints of 1.5 KB during a two-hour outage, hint storage reaches $20{,}000 \times 0.3 \times 1{,}500 \times 7{,}200 \approx 65$ GB spread across coordinators; at a 1 MB/sec per-node replay throttle that is many hours of drain, so the freshness window is set by throttle, not by recovery time.

Edge cases: a hint for a tombstone delivered after the tombstone was purged elsewhere resurrects data, so hint replay must respect grace periods. Consistency level ANY in Cassandra-style systems acknowledges a write stored only as a hint, meaning acknowledged data may be unreadable until replay — availability of writes with zero read visibility. During a partition, both sides accept sloppy writes to the same key, and last-write-wins timestamps, not handoff order, decide the survivor; hint replay preserves original timestamps precisely so it cannot overwrite newer mutations. A coordinator that dies holding the only hint copy converts an acknowledged write into loss, and hints flushed to disk only periodically widen that window.

Decision rules: size the hint window to cover realistic repair-and-restart time (the common 3-hour default) but cap hint disk at a fixed budget, e.g. stop hinting when hint files exceed 10–15% of free disk, because a full disk kills the coordinator for all ranges. Alert when hint accumulation rate implies drain time above your freshness SLO, computed as pending hint bytes divided by replay throttle. Forbid ANY-style hint-only acknowledgement for data where an acknowledged-but-unreadable write is unacceptable (payments, inventory decrements); reserve sloppy quorum for workloads that tolerate the derived stale-read probability, and quantify that probability for your $N$, $R$, $W$ before enabling it. If outages regularly exceed the hint window, the fix is repair capacity, not a longer window.

### Sources

- [Apache Cassandra hints documentation](https://cassandra.apache.org/doc/latest/cassandra/managing/operating/hints.html)
- [Dynamo: Amazon's Highly Available Key-value Store (SOSP 2007)](https://www.allthingsdistributed.com/files/amazon-dynamo-sosp2007.pdf)

## Cheat sheet

- Hinted handoff: stand-in stores write plus hint, delivers on replica recovery.
- Sloppy quorum counts stand-ins toward W; intersection guarantee breaks temporarily.
- Availability bought with freshness and a durability risk window.
- Hints expire; anti-entropy repair remains mandatory.
