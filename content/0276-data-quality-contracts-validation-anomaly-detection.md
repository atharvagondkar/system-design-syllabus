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

## Deep dive — derivations, edge cases and decision rules

Anomaly detection is a multiple-testing problem disguised as monitoring. If a platform runs $m$ checks daily, each with false-alarm probability $\alpha$, expected false alarms per day are $m\alpha$, and with hundreds of checks even $\alpha=0.01$ guarantees daily noise. Threshold choice is therefore a budget decision: pick the tolerable alert rate, divide by check count, and set $z$ thresholds to match, rather than copying a universal three-sigma rule. Detection power has the opposite derivation: to detect a shift of size $\delta$ in a metric with noise $\sigma$, the sample or aggregation window must satisfy roughly $n \geq (z\sigma/\delta)^2$, so small corruptions in low-volume tables are statistically invisible until they accumulate, and deterministic reconciliation checks must cover what statistics cannot.

$$E[\text{false alarms}] = m\alpha, \qquad n \geq \left(\frac{z\sigma}{\delta}\right)^2, \qquad \text{completeness} = 1 - \frac{\text{missing}}{\text{expected}}$$

Freshness and completeness interact in a way single checks miss. A partition can be fresh but incomplete, complete but stale, or — most dangerously — apparently both, when duplicate rows compensate for missing ones in a row-count check while distinct-key counts quietly fall. That is why quality suites pair volume checks with uniqueness and checksum checks: each metric has a blind spot that another covers, and the suite is designed around failure modes, not around available functions. Baselines themselves are data: a rolling mean trained over a period containing an undetected incident learns the corruption as normal, so baseline windows need exclusion of known-bad periods and slow adaptation relative to incident duration.

**Second hypothetical example.** Imagine, hypothetically, a payments pipeline processing 25 million rows daily, with a null rate on a reference field baselined at 0.02% with daily standard deviation 0.004%. A producer bug raising nulls to 0.05% is a shift of $0.03/0.004 = 7.5$ standard deviations, instantly detectable. Sensitivity check: if volume halves during a holiday period to 12.5 million rows, sampling noise grows by about $\sqrt{2}$, yet the same proportional bug remains several sigma out, so detection survives. The harder direction is a subtle bug raising nulls only to 0.025%: at $1.25$ sigma it hides inside normal variation for days, and only a deterministic contract — this field is non-null for settled payments — catches it. If check count across the platform doubles from 400 to 800 without threshold adjustment, expected false alarms double too, and alert fatigue, not missed detection, becomes the binding failure.

Edge cases beyond the familiar list include future-dated event timestamps making freshness look perfect while real data is missing, since $\max(\text{event\_time})$ is easily gamed by one bad clock. Holiday and launch-day seasonality breaks same-weekday baselines precisely when volume matters most, so calendars need explicit event annotations. Contract versioning can strand consumers: a producer honouring contract v2 while a consumer still validates against v1 generates failures that are really coordination debt. Quarantined data often contains the personal data that caused the failure, so quarantine stores need the same access controls as production. Anomaly models retrained automatically on recent data can absorb a slow degradation — a leak growing 1% daily never crosses a threshold tuned for jumps. Finally, quality gates that block publishing need a human override with an audit trail, or the first urgent incident will produce an unlogged bypass that becomes permanent.

Decision rules: if expected false alarms $m\alpha$ exceed the on-call team's daily budget, then raise thresholds or tier checks before adding more, because ignored alerts detect nothing. If a corruption would be financially material but statistically small, then write a deterministic reconciliation check, because power calculations say anomaly detection cannot see it. If a dataset feeds regulated reporting, then block publication on contract failure and serve last-good data with a freshness banner, because a visible stale number beats a silent wrong one. If a check has no owner and no runbook, then delete or demote it to a dashboard, because unowned checks manufacture fatigue without protection.

### Sources
- [Great Expectations documentation: Overview](https://docs.greatexpectations.io/docs/0.18/reference/learn/conceptual_guides/gx_overview/)
- [dbt documentation: Data tests](https://docs.getdbt.com/docs/build/data-tests)

## Cheat sheet

- Contract = schema + semantics + SLA + owner + change process, enforced in CI and runtime.
- Validate structure, statistics, and reconciliation; quarantine failures with reasons.
- Anomaly detection: seasonal baselines, z-scores, freshness/completeness monitors.
- Severity tiers: block gold publishes, warn on bronze; every alert has an owner.
- Display freshness/quality status where consumers actually look.
- Plausible-but-wrong is the enemy; reconciliation and distributions catch it.
