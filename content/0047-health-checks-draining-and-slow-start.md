---
title: Health checks, draining and slow start
group: 3 · Load balancing & traffic
order: 47
---

# Health checks, draining and slow start

## Definition

Health checks are periodic probes — TCP connect, HTTP request to a health endpoint, or protocol-specific checks — that decide whether a backend receives traffic. Draining is the graceful removal of a backend: stop sending new connections/requests while allowing in-flight work to finish within a timeout. Slow start is the mirror on return: ramp a backend's share of traffic gradually over seconds to minutes so cold caches, JIT warmup, and empty connection pools do not cause it to fail under a sudden full load. Together they govern how fleets change membership without dropping requests.

## Intuition

A restaurant host seats parties only at tables whose waiter is present (health check), stops seating new parties at a table whose waiter is ending a shift while letting seated guests finish (draining), and gives a new waiter a few tables first rather than a full section on their first minute (slow start). Skipping any of the three produces a familiar production incident: traffic to dead servers, deploys that reset connections, or a freshly deployed instance melting under load it would handle easily once warm.

## Diagram

```text
LB --health probe every few s--> Backend A/B/C
   fail x2 -> eject A; pass -> slow-start ramp weight 0 -> full
Deploy: stop new requests to A (drain), wait in-flight, then kill.
Passive checks: real error rate ejects faster than probes alone.
```

## How it works / Formal theory

Health check design is a latency-versus-false-positive trade-off. With a 5 s interval and 2 consecutive failures to mark unhealthy, detection takes 5–10 s, during which a dead backend still receives its share of requests and errors them (mitigated by retries to other backends and by passive health checking — ejecting a backend after consecutive 5xx responses observed on real traffic, as Envoy's outlier detection does). Checks that are too aggressive flap: a backend under load responds slowly to probes, gets ejected, its load shifts to peers, they slow down and get ejected — a cascading ejection. Deep health checks that verify database connectivity can eject the whole fleet when the database blips; shallow checks (process up, event loop responsive) plus dependency-aware readiness at startup are usually safer. Kubernetes separates liveness (restart me) from readiness (send me traffic); conflating them causes restart loops during dependency outages.

Draining mechanics differ by layer. L7 balancers stop routing new requests and wait for in-flight ones, typically with a drain timeout of 30–120 s aligned to p99 request duration and client timeouts. L4/connection draining lets existing connections finish but long-lived WebSocket/gRPC connections may never end, so a hard deadline with graceful GOAWAY/close frames is needed. Deploys should sequence: mark unready, wait for balancer propagation (endpoint updates are eventually consistent — allow several seconds), drain, then terminate. Skipping the propagation wait is why rolling deploys drop a trickle of requests.

Slow start quantifies warmup. A JVM service may need 30–60 s of JIT compilation and cache filling before reaching full throughput; sending it full share immediately raises its latency, triggers timeouts and retries, and can eject it via outlier detection, after which the cycle repeats. Implementations ramp effective weight linearly or exponentially from near zero to full over a configured window (AWS ALB slow start: 30–900 s; Envoy: slow start window with aggression parameter). Capacity maths during deploys must account for this: with 20 backends and 2 draining plus 2 warming at half weight, effective capacity is 17/20 = 85% — deploys during peak need headroom or smaller batches.

```text
detection_time ≈ interval x failure_threshold
healthy_capacity_during_deploy = total - draining - warming_discount
required_headroom >= (draining + warming) / fleet_size
```

```text
new backend: weight 0% ──ramp 60s──▶ 100%      draining backend: new reqs 0, in-flight finish ≤ timeout
health: probe every 5s, 2 fails = out, 2 passes = back in (then slow start)
```

## Worked example

Hypothetical: a fleet of 30 instances serves 9,000 requests/s, 300/s each at 70% CPU. A deploy replaces 3 at a time. Without draining, terminating an instance resets its roughly 300 in-flight requests (at 1 s average duration, Little's Law gives ~300 concurrent), producing a visible error spike every deploy wave. With readiness removal, a 10 s propagation wait, and 60 s drain, errors drop to near zero. Without slow start, each new instance receives 300/s immediately while its caches are cold; its p99 hits 4 s, outlier detection ejects it, and the remaining 27 instances absorb extra load at 78% CPU. With a 90 s slow-start ramp, the new instance reaches full share only when warm, and fleet p99 stays flat through the deploy in this hypothetical.

## Comparisons & trade-offs

| Mechanism | Trigger | Protects against | Risk if misconfigured |
|---|---|---|---|
| Active health checks | Periodic probes | Sending traffic to dead backends | Flapping, cascading ejection |
| Passive/outlier detection | Real-traffic errors | Slow-but-up backends | Ejecting during downstream outage |
| Draining | Deploy/scale-in | Reset in-flight requests | Stuck long-lived connections |
| Slow start | Backend joins/returns | Cold-cache overload | Under-using capacity if too slow |
| Readiness vs liveness split | Orchestrator probes | Restart loops | Traffic to unready pods if merged |

## Failure modes & traps

- Deep health checks that fail the whole fleet when a shared dependency blips, converting a partial outage into a total one.
- Terminating instances immediately after marking unready, before balancer endpoint updates propagate.
- No drain deadline for long-lived connections, so deploys hang or get force-killed mid-request anyway.
- Slow start absent for JIT/cache-warm services, causing ejection loops on every deploy.
- Health-check intervals so long that a dead backend errors traffic for minutes; pair active checks with passive ejection and retries.

## Interview follow-ups

**Q: Active vs passive health checking?**

Active probes detect death without sacrificing user requests but can flap and miss partial failure; passive outlier detection uses real outcomes and catches slow/erroring backends. Production systems run both, with ejection caps so a dependency outage cannot eject everyone.

**Q: How long should draining take?**

At least p99.9 request duration, commonly 30–120 s, with a hard cap after which connections are closed gracefully. Align it with client timeouts so drained requests are not retried as duplicates.

**Q: Why did our deploy drop requests despite readiness probes?**

Usually propagation delay: the pod is marked unready but some balancers/clients still hold the old endpoint list. Add a pre-stop sleep of several seconds before shutdown, and ensure connection draining at the L7 tier.

**Q: How do you size slow start?**

Measure time-to-full-throughput for a cold instance under load test; set the ramp to that duration. JVM and cache-heavy services often need 60–300 s; small stateless services may need almost none.

**Q: What headroom do deploys need?**

Enough that draining plus warming instances do not push survivors past safe utilisation. With batches of b out of n and target utilisation u, require u × n/(n−b) to stay below your saturation threshold.

## Cheat sheet

- Detection time ≈ interval × failure threshold; add passive outlier ejection.
- Shallow readiness checks; deep checks eject fleets during dependency blips.
- Drain: stop new work, wait propagation, finish in-flight, hard deadline.
- Slow start ramps weight over measured warmup time (30–900 s typical).
- Deploy capacity = fleet − draining − warming discount; keep headroom.
