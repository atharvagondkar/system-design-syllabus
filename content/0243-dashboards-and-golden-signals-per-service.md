---
title: Dashboards and golden signals per service
group: 12 · Observability
order: 243
---
# Dashboards and golden signals per service

## Definition
A service dashboard is the at-a-glance operational view of one service, organised around its golden signals — latency, traffic, errors, saturation — plus dependency health, recent changes, and business KPIs. Its job during an incident is triage in under a minute: is the service hurting users, since when, how badly versus SLO, and what changed. Dashboards are also the shared picture between the on-call engineer, incident commander, and stakeholders, so they must be legible under stress: consistent layout across services, meaningful scales, and annotations for deploys and incidents.

## Intuition
A dashboard is an argument about what matters, made in advance, when everyone is calm. During an incident nobody designs queries from scratch well; they read the panels past-you chose. Standardising the top row across every service means an engineer paged for an unfamiliar service still knows where error ratio and p99 live. Depth belongs one click down: per-endpoint breakdowns, dependency RED, resource USE panels.

## Diagram

```
[Service dashboard]
  Traffic | Errors | Latency (histogram) | Saturation   (golden signals)
  deploy markers + dependency row + business KPI
```

## How it works / Formal theory
**Layout that works.** Row 1 — user impact: request rate, error ratio (with SLO threshold line), latency p50/p95/p99 (histogram-based, success vs error split), and SLO burn/budget remaining. Row 2 — saturation and capacity: CPU/memory, connection/thread pool utilisation and waiters, queue depth/age, disk/network. Row 3 — dependencies: client-side RED per downstream (DB, cache, each RPC), so 'us or them' is answered visually. Row 4 — changes and context: deploy markers, feature-flag flips, config changes annotated on every graph; instance/version split to spot bad-canary patterns. Business KPI panel (orders/minute, signups) often detects incidents technical signals miss — a payment-provider outage shows as conversion collapse with green technicals.

**Design rules.** Same template for every service (generated from code/infrastructure-as-code, e.g. Grafana dashboards as JSON in Git) with service-specific panels appended, not bespoke snowflakes. Fixed, meaningful y-axis scales where comparison matters; units and legends explicit; time range defaults to last 3–6 hours with incident zoom. Percentiles from histograms, never averaged averages. Avoid vanity panels nobody acts on; every panel should map to a decision. Link panels to logs/traces filtered by service and time range — the dashboard is a launchpad, not a dead end.

**Golden signals per service type.** Request/response: RED. Batch/queue: throughput, failure rate, age of oldest message, processing duration. Storage: IOPS, latency, saturation, errors, capacity headroom. Frontend: Web Vitals (LCP, INP, CLS) from real-user monitoring plus JS error rate. The template adapts; the discipline — symptom first, saturation second, dependencies third — does not.

## Worked example
Hypothetical incident walkthrough: p99 alert fires for checkout. Dashboard row 1: rate normal, error ratio 0.2% (SLO 0.1% — burning), p99 2.4 s vs 600 ms baseline, started 14:03. Annotation: deploy v482 at 14:01. Row 3: fraud-check dependency client p99 2.1 s, other dependencies flat. Row 2: checkout saturation normal. Conclusion inside two minutes: the deploy or the fraud dependency, not checkout capacity. Version-split panel shows errors concentrated on v482 instances → rollback decision before opening a single log. Without annotations and dependency RED, the same diagnosis typically takes 20+ minutes of log archaeology. The dashboard's value is measured in minutes-to-correct-action, and it is built before the incident, not during.

## Comparisons & trade-offs
| Panel group | Signals | Decision it supports |
|---|---|---|
| User impact (golden) | Rate, error ratio vs SLO, p50/p95/p99, burn | Page severity, rollback urgency |
| Saturation | CPU/mem, pool waiters, queue age, disk | Scale, shed load, capacity ticket |
| Dependencies | Client RED per downstream | Us-vs-them, failover, circuit-break |
| Changes | Deploy/flag/config annotations, version split | Rollback or flag-off decision |
| Business KPI | Orders, conversion, signups | Impact sizing, stakeholder updates |
| Deep links | Logs/traces pre-filtered | Next investigation step |

## Failure modes & traps
- **Wall of 60 panels** with no hierarchy; the important four must dominate the top row.
- **Averages and auto-scaled axes** that hide tails and make noise look like incidents (or incidents look like noise).
- **No deploy/change annotations** — the most common root cause rendered invisible.
- **Bespoke per-service layouts** forcing relearning during every incident; template the top, customise below.
- **Dashboards as code-free snowflakes** edited in the UI, unreviewed and unrecoverable; keep them in Git.
- **Green technicals, dead business**: no KPI panel to catch provider/partner failures.
- **Stale panels** querying renamed metrics, silently empty during the incident that matters.

## Interview follow-ups
**Q: What goes in the top row?** A: Golden signals with SLO context: traffic rate, error ratio against budget, latency percentiles, burn rate. If the top row is green, users are probably fine; if red, severity is immediately readable.

**Q: How do you keep dashboards consistent across 200 services?** A: Generate them from a template in code (Grafana JSON/Terraform) parameterised by service, with a standard RED/USE/dependency layout and service-specific panels appended below.

**Q: Why annotate deploys on graphs?** A: Changes cause most incidents. A deploy marker aligned with symptom onset converts correlation into a rollback decision in minutes.

**Q: Dashboard versus alert — division of labour?** A: Alerts decide when to wake someone (symptom burn); dashboards support diagnosis and stakeholder communication once awake. Nobody should need to watch a dashboard to detect an incident.

**Q: How do you validate a dashboard?** A: Game days and incident reviews: can a non-owner answer impact, onset, and likely cause within two minutes? Panels that never inform decisions get deleted.

## Deep dive — derivations, edge cases and decision rules

**Percentiles, histograms, and why panels lie quietly.** A dashboard's latency panel is an estimator, and its error structure decides whether triage conclusions are sound. With histogram buckets, a percentile is interpolated inside a bucket, so if the SLO threshold of 500 ms falls inside a wide 250–1,000 ms bucket, the panel cannot distinguish 480 ms from 900 ms behaviour near the threshold; bucket boundaries should be placed at SLO thresholds deliberately. Sample size matters just as much: the standard error of an error ratio $\hat{p}$ from $n$ requests is $\sqrt{p(1-p)/n}$, so a low-traffic service showing 1% errors over 5 minutes at 2 requests/s ($n = 600$) has a standard error near 0.4 percentage points — the panel is mostly noise wearing a red colour. The second derivation is dashboard load itself. With $P$ panels, $V$ simultaneous viewers, and refresh interval $\Delta$ seconds, query rate against the metrics backend is

$$Q = \frac{P \cdot V}{\Delta} \ \text{queries/s}$$

and each query scans a time range, so cost scales with range as well. During a major incident, $V$ spikes exactly when the metrics system is least able to absorb load; dashboards are part of the incident load profile, not exempt from it.

**Second example (hypothetical).** A checkout dashboard has 24 panels auto-refreshing every 30 seconds. In normal use 5 viewers generate $24 \times 5 / 30 = 4$ queries/s, trivial. During a Sev-1, 60 people open it — executives, support, partner teams — and query rate jumps to 48 queries/s, each scanning 6 hours of high-cardinality series; if each query costs 0.5 CPU-seconds, that is 24 cores of metrics-backend CPU spent redrawing identical graphs. Sensitivity: halving the refresh interval to 15 seconds doubles that to roughly 48 cores with no new information, since underlying scrape intervals are typically 15–60 seconds anyway. Doubling panels to 48 for a "comprehensive" view has the same effect and also slows human triage. The fix is structural: recording rules precomputing the golden signals, a shared incident view with slower refresh, and panel counts held down by template discipline.

**Edge cases beyond the usual list.** Variable defaults are a silent killer: a dashboard templated by environment that defaults to staging will show serene green graphs during a production fire. Annotation floods from automated deploys (dozens per day) can bury the one marker that matters; annotate production changes only, or make annotation sources toggleable. Time-zone and clock-skew issues make cross-service onset comparisons wrong by minutes. Colour-only encoding fails colour-blind engineers and washed-out projector screens; use position, labels, and threshold lines as redundant cues. Cached or CDN-served dashboard snapshots shared in chat go stale while looking authoritative. Finally, per-instance panels during autoscaling mix churn with signal: instance count changes masquerade as traffic changes unless rates are normalised.

**Decision rules.** If a panel's underlying $n$ over its window is small, then show counts beside ratios and widen the window, because ratio noise otherwise drives false triage. If the SLO threshold does not coincide with a histogram bucket boundary, then fix the buckets before trusting the panel, because interpolation error concentrates exactly at the decision point. If viewer count during incidents is large, then serve the incident dashboard from precomputed recording rules with a refresh no faster than the scrape interval, because query load must not compete with the systems being diagnosed. If a panel has not informed a decision in two incident reviews, then delete it, because every panel taxes attention and backend alike.

### Sources
- [Google SRE Book: Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/)
- [Prometheus: Histograms and summaries](https://prometheus.io/docs/practices/histograms/)

## Cheat sheet
- Top row = golden signals vs SLO: rate, error ratio, p50/p95/p99, burn/budget.
- Then saturation (USE), dependency client-RED, change annotations, business KPI.
- Templated as code for every service; consistent layout beats bespoke beauty.
- Histograms not averages; meaningful fixed scales; deep links to logs/traces.
- Annotate deploys/flags/config — changes cause most incidents.
