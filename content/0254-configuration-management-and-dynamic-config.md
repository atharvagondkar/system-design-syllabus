---
title: Configuration management and dynamic config
group: 13 · Architecture patterns
order: 254
---
# Configuration management and dynamic config

## Definition
Configuration management is how systems receive environment-specific and operational settings — endpoints, feature flags, limits, timeouts, credentials references — separate from code, with versioning, validation, safe rollout, and audit. Dynamic config goes further: settings change at runtime without redeploy or restart, propagated via a config service/watch mechanism, enabling kill switches, limit tuning during incidents, and gradual rollouts. The design tension is power versus blast radius: a config push can fix an outage in seconds or cause one fleet-wide, so config deserves the same engineering rigour as code.

## Intuition
Twelve-factor's rule — config in the environment, strict separation from code — exists because the same artefact must run in dev, staging, and production, and because incident response cannot wait for a deploy to raise a timeout. But every dynamic knob is also a way to break production without touching code. Mature systems treat config as a product: schema-validated, versioned, gradually rolled out, instantly revertible, and audited.

## Diagram

```
[Config service: versioned] --> [Watch/poll] --> [App: atomic swap]
        validate before apply; fail to last-known-good, never crash-loop
```

## How it works / Formal theory
**Config taxonomy.** Static/environment config (ports, endpoints, region) set at deploy via environment variables or mounted files from IaC. Dynamic/operational config (feature flags, rate limits, timeouts, sampling rates, kill switches) changed at runtime. Secrets are not config: they belong in a secrets manager with rotation and access control, referenced by config, never committed or logged. Business rules that change frequently may be data (database-backed, admin UI) rather than config — the boundary is who changes it and how fast.

**Mechanisms.** Environment variables/files: simple, immutable per deploy, restart to change. Config services (etcd, Consul KV, ZooKeeper, cloud parameter stores, LaunchDarkly-style flag platforms) with watch/long-poll/streaming updates to SDKs that cache locally: propagation in seconds, local evaluation, last-known-good on outage. GitOps: config in Git, reconciled by controllers (Argo CD/Flux) — review and history free, propagation slower. Schema validation on write and on load (types, ranges, cross-field rules) rejects bad config before it spreads; versioning with monotonic revisions lets clients report which version they run — essential incident forensics ('half the fleet on config v482, half on v483').

**Safe rollout.** Config changes are production changes: review for high-blast-radius keys, staged rollout (canary instances/AZ first, watch golden signals, then fleet), automatic rollback on error-budget burn, audit log of who changed what when, and kill switches tested. Client behaviour on bad/unreachable config: fail to last-known-good or safe defaults, never crash-loop; validate before applying, apply atomically (swap whole config snapshot, not field-by-field torn reads).

**Scale maths.** Hypothetical: 5,000 instances watching a config key; a push triggers 5,000 notifications and potentially a thundering herd of downstream reconnections if the change alters endpoints. Mitigate with jittered apply delays, connection-pool gradual recycling, and hierarchical distribution (regional caches/CDN for config reads). Config read path must not depend on the systems it configures — circular dependencies turn outages into lockouts.

## Worked example
Hypothetical incident: a downstream dependency slows; thread pools fill; the fix is cutting a timeout from 5 s to 800 ms and enabling a kill switch for a non-critical recommendation call. With dynamic config: change reviewed in the config UI, rolled to one AZ, error/latency watched for 5 minutes, then fleet-wide — total 12 minutes, no deploy. Without it: emergency deploy through a frozen pipeline, 90 minutes, during which checkout p99 breaches SLO. Counter-scenario the same week: an engineer sets a rate limit to 0 instead of 10,000 in a free-text field; schema validation (range 100–1,000,000) rejects it at write time. Both stories are the design brief: speed with guardrails. Audit log later shows exactly which config version each instance ran during the incident window.

## Comparisons & trade-offs
| Mechanism | Change speed | Safety controls | Fits | Risk |
|---|---|---|---|---|
| Env vars / files at deploy | Deploy cycle | Code review, immutable | Static/env settings | Slow incident response |
| Config service + SDK cache | Seconds | Validation, staged rollout, audit | Flags, limits, kill switches | Bad push fleet-wide |
| GitOps reconciliation | Minutes | Git review/history | Infra/app config | Slower emergency changes |
| Database + admin UI | Seconds | App-level validation/audit | Business rules | Reinventing config platform |
| Secrets manager | Rotation-driven | Access control, audit | Credentials/keys | Treating secrets as plain config |

## Failure modes & traps
- **Secrets in config files/Git/env dumps**, leaked via logs and crash reports.
- **Unvalidated free-text config** accepting timeout=0 or limit=-1 into production.
- **Fleet-wide instant push** of high-blast-radius changes with no canary or rollback.
- **Config service as hard dependency**: instances crash-looping when it is unreachable instead of using last-known-good.
- **Torn updates** applied field-by-field, creating combinations never tested.
- **No version reporting** from instances, so incident forensics cannot tell who ran what.
- **Knob sprawl**: hundreds of undocumented flags nobody dares remove.

## Interview follow-ups
**Q: Dynamic config or redeploy?** A: Dynamic for operational knobs (limits, timeouts, kill switches, flags) where incident speed matters; redeploy for structural settings. Every dynamic knob needs validation, rollout, and audit proportional to blast radius.

**Q: How do you make config pushes safe?** A: Schema/range validation, review for dangerous keys, staged rollout with golden-signal gates, automatic rollback, versioned snapshots applied atomically, and full audit.

**Q: Config service down — system behaviour?** A: Clients run last-known-good from local cache; new instances use safe defaults or last persisted snapshot. Config unavailability must never cascade into application outage.

**Q: Where do secrets fit?** A: Separate secrets manager with rotation/access control; config holds references. Secrets in config stores/Git/logs are a breach waiting for an audience.

**Q: GitOps versus config service?** A: GitOps gives review/history and suits infrastructure config with minute-scale propagation. Runtime knobs needing second-scale incident response belong in a config/flag service with equivalent guardrails.

## Deep dive — derivations, edge cases and decision rules

**Propagation and herd maths.** Dynamic config has two distinct costs: distributing a version and absorbing the behaviour change it triggers. Suppose $N$ instances watch a key, each notification and fetch costs $b$ bytes, and a fraction $f$ of instances react by reconnecting to a downstream pool. Distribution traffic is roughly $Nb$, trivial for small values, but reconnection load is $fN$ connection setups compressed into the apply window $T_a$. If each setup costs the downstream $c$ milliseconds of CPU, peak added CPU demand is:

$$C \approx \frac{f N c}{T_a}$$

With jitter, $T_a$ becomes the designed spread window rather than the accidental synchrony of a broadcast. The same equation governs flag flips that enable a cache-miss path: the config system may deliver in one second while the downstream experiences a step change in request mix. Version skew adds a second dimension. If instances apply at rate $\mu$ per second, the fleet spends about $N/\mu$ seconds split across versions, and any protocol or schema change must tolerate both versions for at least that long, plus the rollback window. This is why config schemas need backward and forward compatibility windows, not merely validation of the newest shape. A useful budget follows: choose rollout duration so that both $C$ stays below downstream headroom and the skew window stays below the period for which dual-version behaviour has been tested; whichever constraint binds determines the rollout speed, not the config service's delivery speed.

**Second example (hypothetical).** A fleet of 8,000 workers receives a new database endpoint; 60% recycle their pools on apply, each reconnect costing the database proxy 8 ms of CPU. If all apply within 5 seconds, added demand is $0.6 \times 8000 \times 0.008 / 5 \approx 7.7$ CPU-seconds per second, enough to saturate a small proxy tier. Spreading applies with jitter over 120 seconds drops this to about 0.32 cores. Sensitivity check: if fleet size doubles to 16,000 while the window stays 5 seconds, peak demand doubles to roughly 15.4 cores; if the reacting fraction halves because pools recycle lazily, demand halves without slowing the config rollout itself. The lever is therefore not only rollout speed but how violently each instance reacts. Conversely, halving the jitter window to 60 seconds only doubles demand to about 0.64 cores, still safe, so once jitter exists, modest speed-ups are cheap.

**Edge cases beyond the usual list.** A kill switch that defaults to on when config is unreachable can resurrect the feature it was meant to disable during exactly the outage that prompted it; defaults must encode the safe state per key. Percentage rollouts keyed by instance rather than user can flap a user's experience as requests land on differently configured instances. Config that changes timeouts interacts with retry budgets multiplicatively: halving a timeout while doubling retries can increase downstream load. Clock-dependent config, such as scheduled enablement, diverges across instances with skewed clocks. Secrets referenced by config can rotate faster than config propagation, leaving instances pointing at revoked credentials. Audit logs that record values can themselves leak the sensitive settings they were meant to govern. A config client that polls with a fixed interval and no jitter synchronises its fleet's reads into periodic spikes against the config store.

**Decision rules.** If a knob can cause fleet-wide harm within minutes, then require staged rollout and automatic rollback because review alone cannot catch interaction effects. If a setting must change during incidents faster than a deploy, then make it dynamic with schema limits because the alternative is an emergency release under pressure. If applying a change triggers reconnects, cache flushes, or pool recycling, then jitter the apply because synchronised reaction, not notification, is the herd. If a value differs per environment but never during an incident, then keep it in deploy-time config because every dynamic knob adds blast radius. If old and new versions cannot coexist, then treat the change as a migration, not a config push, because version skew is unavoidable. If a flag has not changed in a year, then delete it because stale knobs are untested code paths.

### Sources
- [The Twelve-Factor App: Config](https://12factor.net/config)
- [Kubernetes ConfigMaps](https://kubernetes.io/docs/concepts/configuration/configmap/)

## Cheat sheet
- Separate config from code; secrets in a secrets manager, referenced not embedded.
- Dynamic config via watched service + local cache; last-known-good on outage, atomic snapshot apply.
- Validate schema/ranges on write and load; version everything; instances report config version.
- Staged rollout + auto-rollback + audit: config pushes are production changes.
- Jitter applies to avoid thundering herds; no circular dependency on configured systems.
