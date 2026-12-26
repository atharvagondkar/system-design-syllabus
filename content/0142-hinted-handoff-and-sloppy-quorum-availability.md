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

## Cheat sheet

- Hinted handoff: stand-in stores write plus hint, delivers on replica recovery.
- Sloppy quorum counts stand-ins toward W; intersection guarantee breaks temporarily.
- Availability bought with freshness and a durability risk window.
- Hints expire; anti-entropy repair remains mandatory.
