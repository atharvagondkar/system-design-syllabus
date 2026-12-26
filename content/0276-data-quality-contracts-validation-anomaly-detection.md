---
title: Data quality: contracts, validation, anomaly detection
group: 14 · Data engineering for systems
order: 276
---
# Data quality: contracts, validation, anomaly detection

> 14.1 Pipelines & quality · Priority P1

## Definition

Data quality engineering ensures analytical data is fit for decisions: complete, fresh, valid, and consistent with expectations. Its three mechanisms are data contracts (explicit producer–consumer agreements on schema, semantics, and SLAs), validation (deterministic checks at ingestion and transformation boundaries), and anomaly detection (statistical monitoring for volume, distribution, and freshness shifts that rules did not anticipate). The goal is catching bad data before dashboards, models, or regulators do.

## Intuition

Software teams would never deploy without tests and monitoring; data pipelines historically shipped on hope. The intuition: data is a product with consumers, so it needs an interface contract, automated tests, and production observability — with quarantine instead of silent corruption when checks fail. A wrong number that looks plausible is far more dangerous than a pipeline that visibly stops.

## Diagram

```
[Producer] --data contract: schema, SLA, owner--> [Pipeline checks]
        |  freshness, completeness, uniqueness, anomaly detection
        v
[Quarantine bad data] / [Publish good data]
```

## How it works / Formal theory

A **data contract** specifies schema (fields, types, nullability), semantics (what `revenue` includes, timezone of `event_date`), quality SLAs (freshness < 1 h, completeness > 99.9%, uniqueness on `order_id`), and ownership with a change process. Contracts are enforced in CI for producers (schema registry compatibility) and at runtime for consumers. **Validation** layers: structural (types, ranges, referential integrity), statistical (row counts vs expected, null rates, distinct counts), and reconciliation (sums tie to source control totals). Failures route records or partitions to quarantine with reason codes; publish is blocked or flagged depending on severity. **Anomaly detection** watches metrics over time:

```
z = (x - rolling_mean) / rolling_std; alert if |z| > 3-4 sustained
seasonality-aware baselines: compare vs same weekday/hour history
freshness lag = now - max(event_time); alert beyond SLA x factor
completeness = received_partitions / expected_partitions
```

Tools in this space include Great Expectations, Soda, dbt tests, and Monte Carlo-style observability platforms, but the concepts matter more than brands: checks as code, versioned with pipelines, results stored as time series, alerts routed to owners with runbooks. Quality tiers keep it sane: gold datasets feeding finance/ML get strict gates; exploratory bronze gets monitoring only.

## Worked example

Hypothetical: an orders pipeline feeds revenue reporting. Contract: `order_id` unique and non-null, `amount >= 0`, currency in ISO set, partition complete by 03:00, row count within ±20% of trailing 4-week same-weekday median. One morning, an upstream deploy starts emitting amounts in cents instead of dollars for one region. Structural checks pass (amounts are positive numbers), but reconciliation catches it: regional revenue sum is 100x the control total, and anomaly detection flags mean amount z-score of +18. The partition is quarantined, yesterday's gold table remains published with a freshness warning, producer is paged with sample offending rows, and the fix backfills one partition. Without the statistical layer, the company would have reported a fantasy revenue spike — the exact failure this discipline exists to prevent.

## Comparisons & trade-offs

| Mechanism | Catches | Misses | Cost |
| --- | --- | --- | --- |
| Schema contracts | Breaking changes, type drift | Semantic changes (cents vs dollars) | Producer coordination |
| Deterministic validation | Nulls, ranges, duplicates, FK breaks | Plausible-but-wrong values | Check maintenance |
| Reconciliation | Systematic scaling/omission | Errors mirrored in control total | Source cooperation |
| Anomaly detection | Unknown unknowns, drift | Slow gradual degradation | False positives, tuning |
| Human review | Contextual nonsense | Scale, nights/weekends | Slow, expensive |

## Failure modes & traps

- **Alert fatigue**: hundreds of noisy checks, all ignored. Tier severity, tune thresholds seasonally, delete checks nobody acts on.
- **Checks without owners**: a failing test with no named owner and runbook is decoration.
- **Validating only structure**: perfectly typed garbage passes; semantic and reconciliation checks catch the expensive errors.
- **Quarantine without replay path**: bad data parked forever and quietly forgotten; quarantine needs fix-and-reprocess workflow and ageing alerts.
- **Blocking everything on any failure**: over-strict gates make pipelines brittle and teams bypass them; severity tiers decide block vs warn.
- **No quality metadata for consumers**: dashboards should display freshness and last-check status, not present stale data as live.
- Testing in the warehouse after publish instead of gating before consumers read.

## Interview follow-ups

**Q: Producer team keeps breaking your pipeline. Structural fix?** A: Contract with CI enforcement on their side, schema registry compatibility, shared SLA and on-call, and quarantine so their breakage stops at the boundary — plus escalation via data-product ownership.
**Q: How do you detect silent data loss (events simply missing)?** A: Completeness checks against expected volume models, source-side counts/heartbeats, sequence-gap detection, and freshness monitors — absence needs its own detectors.
**Q: False positives from anomaly detection?** A: Seasonal baselines, sustained-deviation requirements, severity routing, and feedback loops to tune; measure alert precision like any product metric.
**Q: Quality gates for ML features vs BI?** A: ML needs distribution drift and training-serving consistency checks; BI needs reconciliation and freshness. Same framework, different check suites.
**Q: Where do checks run?** A: At ingestion (contract), after each transform layer (validation), continuously on published tables (anomaly/freshness) — shift left, but monitor the served product too.

## Cheat sheet

- Contract = schema + semantics + SLA + owner + change process, enforced in CI and runtime.
- Validate structure, statistics, and reconciliation; quarantine failures with reasons.
- Anomaly detection: seasonal baselines, z-scores, freshness/completeness monitors.
- Severity tiers: block gold publishes, warn on bronze; every alert has an owner.
- Display freshness/quality status where consumers actually look.
- Plausible-but-wrong is the enemy; reconciliation and distributions catch it.
