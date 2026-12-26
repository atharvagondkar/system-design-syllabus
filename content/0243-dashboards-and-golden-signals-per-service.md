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

## Cheat sheet
- Top row = golden signals vs SLO: rate, error ratio, p50/p95/p99, burn/budget.
- Then saturation (USE), dependency client-RED, change annotations, business KPI.
- Templated as code for every service; consistent layout beats bespoke beauty.
- Histograms not averages; meaningful fixed scales; deep links to logs/traces.
- Annotate deploys/flags/config — changes cause most incidents.
