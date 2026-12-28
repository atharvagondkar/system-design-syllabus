---
title: Real-user monitoring vs synthetic checks
group: 12 · Observability
order: 248
---
# Real-user monitoring vs synthetic checks

## Definition
Real-user monitoring (RUM) measures performance and errors as experienced by actual users on real devices and networks, via instrumentation in the browser/app reporting timings (Web Vitals: LCP, INP, CLS), resource loads, and JS errors. Synthetic checks run scripted probes from controlled locations at fixed intervals — uptime checks, API health probes, scripted user journeys (login → checkout) — regardless of whether any user is present. RUM tells you what users actually suffered; synthetics tell you whether the system works right now, including at 3 a.m. with zero traffic, and give clean before/after comparisons.

## Intuition
Synthetics are the smoke detector test button: controlled, repeatable, catches total failure fast, but the test fire is not a real fire. RUM is the incident report from occupants: messy, biased by who showed up, but ground truth about experience across the long tail of devices, geographies, and network conditions your lab never reproduces. Mature teams run both and know which question each answers.

## Diagram

```
RUM:       [Real browsers/apps] --> [Web Vitals p75: LCP, INP, CLS]
Synthetic: [Probes on schedule] --> [Availability + latency baseline]
```

## How it works / Formal theory
**RUM mechanics.** A small JS/app SDK captures Navigation/Resource Timing, Web Vitals (Largest Contentful Paint for load, Interaction to Next Paint for responsiveness, Cumulative Layout Shift for stability — assessed at p75 per Google's thresholds: LCP ≤2.5 s, INP ≤200 ms, CLS ≤0.1 for 'good'), long tasks, and errors, beaconed to a collector with sampling (100% of errors, sampled timings at scale). Segment by device class, connection type, geography, page template, release version — aggregates hide the suffering segment (median fine, p75 on mid-range Android in one region terrible). RUM data is also the field data behind search ranking signals (CrUX), so it carries SEO weight synthetics do not.

**Synthetic mechanics.** Probes from multiple regions every 30 s–5 min: simple HTTP status/latency checks, TLS certificate expiry, DNS resolution, and multi-step browser journeys with assertions (element present, total price correct). Deterministic environment enables regression detection per deploy and SLA measurement independent of traffic. Alerting on synthetic failure is fast and low-noise — but probes must traverse the real path (CDN, WAF, auth with test accounts) or they certify a path users do not take, and must not pollute analytics/business metrics (tag and exclude synthetic traffic).

**Division of labour.** Availability paging: synthetics (fast, traffic-independent) plus server-side SLO burn. Experience quality and prioritisation: RUM percentiles by segment. Deploy verification: synthetic journeys in CI/pre-prod plus RUM canary comparison. Third-party impact: RUM shows which tag/script hurts real users; synthetics with waterfall capture show it reproducibly. Privacy/consent: RUM collects user-adjacent data — minimise, anonymise IPs, respect consent regimes; synthetics avoid the issue entirely.

## Worked example
Hypothetical: after a frontend release, synthetic checks stay green (p50 LCP 1.4 s from probe locations on fast networks) while RUM p75 LCP for mid-range Android users in one large market degrades from 2.8 s to 4.1 s — a new hero image at 900 KB uncompressed for that device class. Server metrics show nothing; conversion in that segment dips 3%. RUM segmentation finds it within a day; fix is responsive images and format negotiation, verified by RUM p75 recovery over the following week and a synthetic budget check (page weight/LCP assertion in CI) to prevent recurrence. Conversely, at 03:00 a certificate on a regional endpoint expires: zero users affected initially, synthetic probe pages within 2 minutes, fixed before morning traffic. Each system caught what the other structurally misses.

## Comparisons & trade-offs
| Dimension | RUM | Synthetic |
|---|---|---|
| Data source | Real users/devices/networks | Scripted probes, controlled env |
| Traffic dependence | Needs users; sparse at night/small pages | Runs always, incl. pre-launch |
| Representativeness | Ground truth incl. long tail | Lab conditions, few locations/devices |
| Alerting speed/precision | Noisier, aggregation delay | Fast, deterministic |
| Regression comparison | Confounded by traffic mix shifts | Clean before/after |
| Privacy/consent | Must minimise and obtain consent | None |
| Cost shape | Per-session/event volume | Per-check/location |

## Failure modes & traps
- **Only synthetics**: green probes while real users on cheap devices suffer — the classic blind spot.
- **Only RUM**: no signal at low traffic, slow detection of total outages, nothing pre-launch.
- **Averaging RUM** instead of p75/p95 by segment; the median user is not the suffering user.
- **Synthetic journeys that skip auth/CDN/WAF**, certifying an unused path.
- **Synthetic traffic polluting analytics** and conversion metrics; tag and exclude it.
- **RUM payload bloat**: the monitoring script itself hurting LCP/INP; budget its size and defer loading.

## Interview follow-ups
**Q: Which pages you at 3 a.m. for an outage?** A: Synthetics plus server-side SLO burn — both traffic-independent. RUM confirms user impact once traffic exists but is too sparse/noisy as the primary pager.

**Q: Why p75 for Web Vitals?** A: Google's field thresholds assess the 75th percentile per segment: it represents a bad-but-common experience without letting extreme outliers dominate. Track p75 by device/geo/template, not a global average.

**Q: How do synthetics help deploys?** A: Scripted journeys against staging/canary with assertions and performance budgets catch broken flows and weight regressions deterministically before users do.

**Q: RUM shows degradation, synthetics green. Who is right?** A: Both — they measure different populations. Segment RUM by device/geo/version to find the affected cohort; reproduce with a matching synthetic profile.

**Q: Privacy constraints on RUM?** A: Collect timings, not content; anonymise IPs, avoid user IDs or hash them, respect consent, set short retention. Design the schema so it cannot leak form data or URLs with tokens.

## Deep dive — derivations, edge cases and decision rules

**Detection latency, false pages, and segment sample sizes.** Synthetic alerting is a sequential decision problem. With probe interval $I$, a requirement of $k$ consecutive failures, and failures confirmed across regions, worst-case detection time is roughly $kI$ plus probe execution and notification delay, while the false-page probability per probe cycle falls as $q^k$ if a healthy probe fails spuriously with probability $q$ and failures are independent. That independence assumption is the weak point: a shared DNS or CDN fault fails all regions together, so multi-region voting protects against local probe noise, not against common-mode paths — which, to be fair, are often real user impact anyway. RUM has the mirror problem: estimating a segment's p75 needs enough sessions in that segment. For a quantile at level $\tau$, estimation variance scales as $\tau(1-\tau) / (n f(x_\tau)^2)$ where $f$ is the density at the quantile; practically, segments with under a few hundred sessions per reporting window produce p75 values that jump around by hundreds of milliseconds week to week. Sampling RUM at rate $s$ divides $n$ by $1/s$, so aggressive sampling silently destroys exactly the small-segment visibility RUM exists to provide:

$$n_{\text{segment}} = N \cdot s \cdot w_{\text{segment}}$$

with $w$ the segment's share of sessions. Design sampling per segment (keep 100% of errors and rare segments, sample the abundant ones), not uniformly.

**Second example (hypothetical).** A retailer runs synthetic checkout journeys every 60 seconds from 5 regions, paging when at least 3 regions fail twice consecutively. A total outage is detected in about 2–3 minutes. If each probe has a spurious failure probability of 1%, two consecutive failures in one region occur with probability $10^{-4}$ per cycle, and requiring 3 regions makes false pages rare — unless the spurious cause is shared, such as the synthetic account's password expiring, which fails everywhere at once. On the RUM side, the site sees 400,000 sessions/day; a segment of mid-range Android users in one country is 0.3% of traffic, 1,200 sessions/day. At 10% uniform sampling that is 120 beacons/day, far too few for a stable daily p75. Sensitivity: halving the probe interval to 30 seconds cuts detection to about 1–1.5 minutes but doubles probe cost and load on checkout, including synthetic orders to clean up. Raising RUM sampling for the small segment to 100% while keeping 5% elsewhere costs little total volume and turns its p75 into a usable signal.

**Edge cases beyond the usual list.** Consent refusal and ad-blockers bias RUM toward users who accept tracking, who are not a random sample of devices or regions. Synthetic journeys that create real orders, emails, or payments pollute downstream systems and can trigger fraud controls that then block the probes. Warm-cache probes measure a CDN path first-time users never get; cold-cache profiles are needed for landing-page truth. RUM beacons lost when users close tabs mid-load censor exactly the slowest experiences, biasing LCP optimistic. Third-party tags can dominate INP while being invisible to synthetics that block third parties for determinism. Certificate and DNS synthetics pass while an expired intermediate or misconfigured TLS for older clients breaks a device segment only RUM sees.

**Decision rules.** If the question is "is it down right now", then page from synthetics plus server SLO burn, because both are traffic-independent. If the question is "which users suffer", then segment RUM by device, geography, and release before averaging, because aggregates hide the affected cohort. If a segment's sampled $n$ is under a few hundred per window, then raise its sampling rate or lengthen the window, because its p75 is noise. If synthetics are green and RUM is red, then believe both and hunt the segment or path difference, because they measure different populations by design.

### Sources
- [web.dev: Web Vitals](https://web.dev/articles/vitals)
- [web.dev: Defining Core Web Vitals thresholds](https://web.dev/articles/defining-core-web-vitals-thresholds)

## Cheat sheet
- RUM = real experience (Web Vitals p75: LCP ≤2.5s, INP ≤200ms, CLS ≤0.1), segmented by device/geo/version.
- Synthetics = controlled probes/journeys, traffic-independent, fast paging, clean regression checks.
- Page on synthetics + SLO burn; prioritise experience work from RUM segments.
- Tag/exclude synthetic traffic from analytics; budget RUM script weight.
- Green synthetics + red RUM means a segment problem — segment until it appears.
