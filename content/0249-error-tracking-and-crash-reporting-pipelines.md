---
title: Error tracking and crash reporting pipelines
group: 12 · Observability
order: 249
---
# Error tracking and crash reporting pipelines

## Definition
Error tracking pipelines capture application exceptions and client crashes, group them into issues by fingerprint, enrich with context (release, user impact, breadcrumbs, stack traces with source maps/symbolication), and route them to owners with alerting on new/regressed/high-impact issues. Systems like Sentry, Crashlytics, and Bugsnag exemplify the category. The design problems are volume (a bad deploy can generate millions of identical events), grouping quality (same bug, many stack shapes; different bugs, same top frame), privacy (stack locals and request data leak PII), and signal discipline (alerting on issue deltas, not raw error counts).

## Intuition
Raw error logs answer 'something failed'; error tracking answers 'this bug, introduced in release 482, affects 3,200 users, is getting worse, and belongs to the checkout team'. Grouping is the core transformation: a million events become one issue with a count, a first-seen, and a trend. Without it, error visibility scales with log-reading stamina, which is to say it does not scale.

## Diagram

```
[App crash] --> [SDK: stack + breadcrumbs] --> [Ingest: sample/group]
                                                    |
                                                    v
                              [Issue tracker: release health, alerts]
```

## How it works / Formal theory
**Capture and transport.** SDKs in browser/mobile/backend capture unhandled exceptions, handled errors reported explicitly, breadcrumbs (preceding actions, network calls, navigation), and context (release, environment, device, user ID hash). Events are queued and sent asynchronously with client-side sampling/rate limiting so an error storm cannot take down the app or the pipeline; offline mobile crashes upload on next launch. Server-side ingestion validates, scrubs PII (field denylists, pattern scrubbing for tokens/cards), symbolicates minified JS via source maps and native crashes via dSYM/proguard mappings uploaded per release, then fingerprints.

**Fingerprinting/grouping.** Default grouping hashes exception type + normalised stack frames (in-app frames weighted, line numbers and memory addresses stripped). Custom fingerprints override for known patterns (e.g. group all 'payment declined: insufficient_funds' as one issue, or split by error code). Grouping quality is a precision/recall trade: over-merge hides distinct bugs inside one issue; under-merge floods the inbox with duplicates. Regression detection: an issue resolved in release X reappearing in X+2 is a regression and alerts differently from a brand-new issue.

**Volume and cost control.** Ingest quotas per project, spike protection (drop/sample beyond thresholds while preserving counts), deduplication, and retention tiers. A single crash loop on a popular app version can produce orders of magnitude more events than baseline; the pipeline must degrade by sampling, never by collapsing — and counts must remain approximately truthful for impact assessment.

**Workflow integration.** Issues assigned by code ownership (CODEOWNERS/stack path rules), linked to tickets, alert rules on new issue in production, regression, or user-impact threshold (e.g. >100 users/hour), release health dashboards (crash-free sessions/users rate per version — the mobile standard, target often 99.5%+), and deploy markers so 'introduced in' is computed, not guessed. Privacy and compliance: scrubbing rules tested with synthetic PII, data residency, retention limits, and access control — error payloads are a classic accidental PII store.

## Worked example
Hypothetical: a mobile release ships a crash on app startup for one Android OEM's devices. Crash-free users drops from 99.7% to 98.9% within 3 hours; the pipeline groups 480,000 crash events into one issue (same fingerprint), identifies release 7.4.0 as first-seen, device model concentration 92% one OEM, and alerts the owning team via regression/new-issue rule with user impact attached. Symbolication maps the native stack to a null dereference in the new image-loader initialisation. Rollout halted at 15% via staged release; fix shipped next day. Without grouping, the same signal is half a million log lines; without release health, the team debates severity instead of reading it off the dashboard. Sampling under spike kept ingestion cost bounded while preserving counts within a few percent.

## Comparisons & trade-offs
| Pipeline stage | Job | Failure if weak |
|---|---|---|
| SDK capture | Exceptions, breadcrumbs, context, offline queue | Missing crashes, app overhead |
| Scrubbing | Remove PII/secrets before storage | Breach via error payloads |
| Symbolication | Source maps, dSYM, mappings per release | Unreadable minified/native stacks |
| Fingerprinting | Group events into issues | Flood of duplicates or hidden distinct bugs |
| Spike/quota control | Sample under storms, keep counts | Pipeline collapse or cost explosion |
| Alerting/workflow | New/regression/impact alerts, ownership routing | Inbox nobody reads |

## Failure modes & traps
- **Alerting on raw error count** instead of new/regressed/high-impact issues; storms page repeatedly for one bug.
- **PII in breadcrumbs/locals/request bodies** stored for months; scrub by default, allowlist fields.
- **Missing source maps/symbols for a release**, making its crashes unreadable exactly when they spike.
- **Over-merged grouping** hiding a new bug inside a known noisy issue; review top issues' stack diversity.
- **No release tagging**, so 'introduced in' and regression detection are guesswork.
- **Error reporting that blocks or crashes the app** when the network or pipeline is down; async, bounded, fail-silent.
- **Treating crash-free rate as vanity** instead of a release gate with halt thresholds.

## Interview follow-ups
**Q: How does fingerprinting group errors?** A: Hash of exception type plus normalised in-app stack frames, stripping line numbers/addresses. Custom fingerprints split or merge known patterns. Quality is precision/recall: over-merge hides bugs, under-merge floods.

**Q: Error storm from a bad deploy — pipeline response?** A: Client and server rate limits, spike sampling that preserves approximate counts and user impact, one grouped issue alerting once, and staged-rollout halt based on crash-free rate.

**Q: Crash-free users vs crash count?** A: User/session-based rates measure impact and gate releases; raw counts are dominated by crash loops from few devices. Report both, gate on crash-free rate.

**Q: How do you keep PII out?** A: SDK-side field filtering, server-side scrubbing rules with tests, no request bodies by default, hashed user IDs, retention limits, and access control on the error store.

**Q: Regression detection mechanics?** A: Issue resolved at release X, events reappear in later release → regression alert to the resolver/owner with the reintroducing release identified from first-seen-in-version data.

## Deep dive — derivations, edge cases and decision rules

**Sampling estimators and the difference between events and users.** Under spike sampling, the pipeline stores each event with probability $s$ and must still report truthful impact. The natural estimator of total events from $m$ stored events is $\hat{N} = m/s$, with relative standard error approximately $\sqrt{(1-s)/(Ns)}$: precision depends on stored count, not on how violent the storm was. Distinct-user impact is harder, because sampling events thins each user's events unevenly; a user with one crash is kept with probability $s$, a crash-looping user with 100 events is kept almost surely, so sampled data over-represents loopers in user counts unless the SDK deduplicates per user or sampling is keyed by user ID. Crash-free rate has its own arithmetic: if $U$ users are active and $C$ crash at least once, the rate is $1 - C/U$, and its sensitivity to a bug affecting a device segment of share $w$ with crash probability $d$ is a drop of $w d$ — small segments with total breakage barely move the headline number. Grouping quality can be framed as precision and recall over event pairs: over-merging raises recall and destroys precision, and the cost asymmetry (a hidden new bug versus inbox noise) should decide where on that curve to sit:

$$\hat{N} = \frac{m}{s}, \qquad \text{crash-free} = 1 - \frac{C}{U}, \qquad \Delta\text{crash-free} \approx -w d$$

**Second example (hypothetical).** A backend service normally sends 3,000 error events/minute; a bad deploy pushes it to 240,000/minute. Spike protection samples at $s = 1/40$ above quota, storing about 6,000/minute. Over a 20-minute incident, stored events are roughly 120,000 and $\hat{N} = 4.8$ million with relative error near $\sqrt{1/120{,}000} \approx 0.3\%$ — counts stay trustworthy while ingest cost is bounded. The grouped issue shows one fingerprint dominating, first seen in the new release, affecting an estimated 38,000 distinct users. Sensitivity: if sampling were ten times more aggressive ($s = 1/400$), stored events fall to 12,000 and count error rises only to about 0.9%, still fine for impact, but rare secondary fingerprints — the second bug hiding behind the first — may be sampled away entirely. Halving the storm duration halves stored samples and barely changes precision, which is why sampling beats dropping: dropping the tail of a storm destroys the recovery signal.

**Edge cases beyond the usual list.** Fingerprint churn after a refactor or minifier change splits one long-standing issue into a "new" issue, firing new-issue alerts and resetting trend history. Symbolication with mismatched build IDs produces confidently wrong stacks. Breadcrumb ring buffers overwrite the early actions that caused the crash with later noise. Offline mobile queues upload days later with old timestamps, making a fixed bug look regressed. Scrubbing rules that strip variable parts of messages can accidentally merge distinct errors whose only difference was the scrubbed field. Release-adoption bias means early adopters (newer devices, one platform) dominate a new version's crash data, so segment comparisons mislead until rollout widens.

**Decision rules.** If event volume spikes orders of magnitude above baseline, then sample with preserved counts rather than dropping, because impact estimation must survive the storm. If a segment is small but strategically important, then alert on segment-level crash-free rate, because the global rate dilutes total breakage by segment share $w$. If grouping precision is in doubt, then inspect stack diversity inside top issues before trusting counts, because over-merge hides new bugs inside known noise. If symbols or source maps for a release are missing, then block or slow the rollout, because unsymbolicated crashes during a spike are undebuggable when it matters most.

### Sources
- [Sentry documentation: Issues](https://docs.sentry.io/product/issues/)
- [Firebase Crashlytics documentation](https://firebase.google.com/docs/crashlytics)

## Cheat sheet
- Group by fingerprint (type + normalised in-app frames); one issue, count, trend, user impact.
- Symbolicate per release (source maps/dSYM); tag every event with release/environment.
- Alert on new, regressed, high-impact issues — not raw counts; route by code ownership.
- Spike sampling preserves counts; SDK async and fail-silent; scrub PII by default.
- Crash-free sessions/users per release as the rollout gate.
