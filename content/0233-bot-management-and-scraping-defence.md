---
title: Bot management and scraping defence
group: 11 · Security & privacy
order: 233
---
# Bot management and scraping defence

## Definition
Bot management is distinguishing automated traffic — scrapers, credential stuffers, ticket scalpers, spam and fake-account factories, and legitimate crawlers — from human users, and applying proportionate responses: allow, challenge, throttle, serve degraded/stale content, or block. Scraping defence specifically protects content, pricing, inventory, and APIs from bulk extraction that undermines the business or overloads infrastructure. Modern bots run real browsers, residential proxy networks, and human click farms, so single signals (user-agent, IP reputation) are weak; defence is a risk-scoring system, not a blocklist.

## Intuition
A nightclub door policy rather than a wall. Some automation is welcome (search crawlers, uptime checks, accessibility tools), some is tolerated at low rates, and some exists to steal inventory or accounts. You cannot perfectly identify intent at the door, so you layer cheap checks first, escalate friction only for suspicious behaviour, and protect the valuable rooms (checkout, login, pricing API) more heavily than the lobby (marketing pages). Every false positive is a real customer turned away, which caps how aggressive you can be.

## Diagram

```
[Traffic] --> [Bot signals: fingerprint, behaviour, rate]
                    | human            | bot
                    v                  v
                 [Allow]        [Challenge / throttle / block]
```

## How it works / Formal theory
**Signals.** Network: IP/ASN reputation, datacenter vs residential ranges, proxy/VPN detection, geo velocity. Client fingerprint: TLS/JA3-JA4 fingerprints, HTTP/2 settings, header order, canvas/WebGL/font fingerprints, automation artefacts (WebDriver flags, headless quirks). Behavioural: request rate and regularity, mouse/keystroke dynamics, navigation paths (hitting API endpoints without loading assets), session depth, time-on-page. Account/transaction: credential-stuffing patterns (many usernames, few IPs or vice versa), velocity of signups, payment failures, inventory holds without purchase. Aggregate signals usually beat per-request ones: one request looks human; ten thousand with identical timing do not.

**Response ladder.** Score risk per session/request, then: allow; silent telemetry (log and learn); rate-limit or queue; proof-of-work or CAPTCHA challenge (noting accessibility costs and solver services); require authentication; serve watermarked/degraded data (delayed prices, lower-resolution images) to suspected scrapers; block. Honeypots — invisible links/fields, fake endpoints, canary records — catch naive bots with near-zero false positives. For APIs, the durable fix is product-shaped: authenticated keys, per-key quotas, pricing that makes scraping uneconomic, and official data feeds that remove the incentive.

**Credential stuffing and account abuse** deserve separate treatment: breached-password screening at login/signup, MFA/passkeys, per-account and per-IP velocity limits, and device recognition. **Scalping/inventory bots**: queueing with randomised admission, per-account purchase limits, payment-instrument velocity checks, and holding inventory only briefly.

**Economics.** Attackers use residential proxies at roughly per-GB prices and CAPTCHA-solving services at fractions of a cent per solve, so defences that raise attacker cost per successful action above its resale value win even if imperfect. Measure: bot share of traffic, challenge solve rate, false-positive rate (support tickets, conversion delta in holdout), origin load saved, and revenue protected.

## Worked example
Hypothetical: a ticketing site sees 1 million requests/minute at on-sale; analysis suggests 70% automated. Origin can serve 120,000 dynamic requests/minute. Design: CDN caches event pages (95% hit ratio removes most read load); a virtual waiting room admits sessions to checkout at 8,000/minute with randomised order within arrival windows, so speed of refreshing buys nothing; risk scoring combines fingerprint, behaviour, and account age — high-risk sessions get challenges before queue entry, known-good accounts skip friction; per-account limit 4 tickets, per-payment-instrument velocity checks, inventory holds expire in 8 minutes. Suppose challenges filter 80% of bots at a 1% human false-positive rate: bot checkout attempts fall from ~35,000/minute-equivalent demand to ~7,000, humans retain ~99% success, and support load from false positives is measurable against a 5% no-challenge holdout. Numbers are illustrative; the discipline is measuring both bot suppression and human harm.

## Comparisons & trade-offs
| Defence | Strength | False positives | Attacker adaptation | Best layer |
|---|---|---|---|---|
| IP/ASN blocklists | Stops datacenter bots | VPN/corporate NAT users | Residential proxies | Edge, coarse |
| Rate limiting per IP/account | Bounds damage | Shared NATs, viral events | Distributed low-rate bots | Edge + API |
| Fingerprinting (TLS/browser) | Catches automation frameworks | Privacy browsers, new devices | Real browsers, fingerprint spoofing | Edge scoring input |
| Behavioural analysis | Catches distributed bots | Power users, accessibility tech | Human farms, ML mimicry | Session scoring |
| CAPTCHA/proof-of-work | Raises cost per attempt | Accessibility harm, conversion loss | Solver services | High-risk actions only |
| Auth + quotas + paid API | Removes scraping incentive | None for legit users | Account farming | Product design |

## Failure modes & traps
- **Blocking by user-agent or datacenter IP alone** while attackers rotate residential proxies and real Chrome.
- **CAPTCHA on every visit**: conversion and accessibility damage dwarf the bot savings; reserve friction for risky actions.
- **Per-IP limits behind carrier-grade NAT** punishing thousands of mobile users sharing one address.
- **Forgetting legitimate bots**: blocking search crawlers, link previewers, and uptime monitors hurts revenue and SEO.
- **Protecting pages but not the JSON API** the pages call — scrapers go straight to the cheaper endpoint.
- **No false-positive measurement**: celebrating blocked requests while quietly blocking buyers.
- **Static rules**: bot operators probe and adapt within days; scoring models and signals need continuous tuning.

## Interview follow-ups
**Q: How do you tell a scraper from a power user?** A: Aggregate behaviour over a session and across accounts: asset-less API access, metronomic timing, breadth of catalogue coverage, fingerprint consistency, and value extracted per session. Single requests are ambiguous; patterns are not, and responses should be graduated.

**Q: CAPTCHAs are being solved cheaply. Now what?** A: Raise cost elsewhere: authenticated quotas, queueing that removes speed advantage, per-account/instrument velocity limits, degraded data for suspects, and pricing/API products that make legitimate access cheaper than evasion.

**Q: Where do you enforce — CDN, gateway, or app?** A: All three with different jobs: CDN/edge for volume shedding and fingerprinting, gateway for per-key quotas, app for account/transaction risk where business context lives.

**Q: How do you avoid harming accessibility tools and privacy browsers?** A: Never use one signal as a hard block; offer alternative verification paths, keep challenges accessible, and monitor false positives segmented by client type.

**Q: What metric proves bot defence works?** A: Paired metrics: bot success rate (fake accounts, stuffed logins, scraped coverage) down, while human conversion and challenge-pass rates hold in a holdout comparison. Blocked-request count alone proves nothing.

## Deep dive — derivations, edge cases and decision rules

**Derivation: base rates decide whether a signal is usable.** Let bot prevalence be $p$, a detector with sensitivity $Se$ (catches bots) and specificity $Sp$ (passes humans). Among flagged sessions, the fraction truly bots is, by Bayes' rule:

$$P(\text{bot}\mid\text{flag}) = \frac{Se \cdot p}{Se \cdot p + (1-Sp)(1-p)}$$

With $p = 0.05$, $Se = 0.95$, $Sp = 0.99$: numerator $0.0475$, false-flag term $0.01 \times 0.95 = 0.0095$, so precision is $0.0475/0.057 \approx 83\%$ — one in six challenged users is human. If prevalence falls to $p = 0.005$ on a quiet page, precision collapses to about $32\%$ at the same detector quality, so the identical rule that is fair at checkout during an on-sale is abusive on a marketing page. This is why responses must be graduated and prevalence-aware: challenge where $p$ and value-at-risk are high, merely log where they are low. Attacker economics give the second equation: defence wins when cost per successful bot action exceeds its value $V$. If a challenge costs the attacker $c$ per attempt (solver fee, proxy bandwidth, aged accounts) and only fraction $s$ of attempts succeed, effective cost is $c/s$; raising friction is worthwhile only while marginal human conversion loss stays below marginal bot-value destroyed.

**Second hypothetical example.** Hypothetical: a classifieds site gets 2 million sessions/day, $p = 0.08$ bots (160,000), mostly scraping listings. A scoring rule with $Se = 0.90$, $Sp = 0.995$ flags $144{,}000$ bots and $0.005 \times 1{,}840{,}000 = 9{,}200$ humans; precision $\approx 94\%$, human challenge rate 0.5%. Sensitivity: if a viral event halves bot prevalence to $p = 0.04$ while human traffic surges, false flags roughly double in absolute terms while true flags halve, precision falls to about $88\%$, and support tickets spike unless thresholds adapt. If specificity improves to $Sp = 0.999$ via better fingerprinting, false flags drop fivefold to 1,840/day at unchanged catch rate — specificity, not sensitivity, is the lever when humans dominate. If instead sensitivity rises to $0.98$ at $Sp = 0.99$, extra bots caught (12,800) come with 9,200 extra humans challenged, a poor trade if each challenged human converts at even modest value. So tune thresholds on precision and human harm, not raw blocks.

**Edge cases beyond the basics.** (1) *Legitimate automation you forgot:* payment webhooks, partner integrations, accessibility screen readers, and corporate security scanners tripping bot rules. (2) *Account-age laundering:* bots farming aged, reputable accounts so account signals invert. (3) *Low-and-slow scraping* under every rate limit, detectable only by catalogue-coverage patterns across accounts. (4) *Challenge fatigue attacks:* deliberately triggering challenges for a victim IP/account to deny them service. (5) *Fingerprint collisions* for identical managed devices (school Chromebooks) making many humans look like one bot. (6) *Data poisoning:* bots behaving humanly to train your model that scraping patterns are normal. (7) *Legal/ToS mismatch:* blocking research or price-comparison crawlers your business actually wants, or violating accessibility obligations with inaccessible challenges.

**Decision rules.** If prevalence and value-at-risk are both high (login, checkout, on-sale), then challenge aggressively, because precision and payoff justify friction. If prevalence is low (content pages), then log and rate-limit only, because Bayes guarantees most flags would be humans. If scrapers target data rather than actions, then degrade or delay data for suspects and sell an official API, because removing value beats identifying bots. If false positives concentrate in a client class (NAT, privacy browser, assistive tech), then exempt that signal from hard blocks, because correlated errors punish a population, not abusers. If attacker cost per success is already above resale value, then stop adding friction, because further defence only taxes humans. If a signal is cheap for attackers to rotate (user-agent, single IP), then use it only as a weak scoring input, never a block rule, because adaptation is immediate.

### Sources
- [OWASP Automated Threats to Web Applications](https://owasp.org/www-project-automated-threats-to-web-applications/)
- [RFC 9309: Robots Exclusion Protocol](https://www.rfc-editor.org/rfc/rfc9309)

## Cheat sheet
- Score risk from network + fingerprint + behaviour + account signals; respond on a ladder, not block/allow.
- Protect valuable actions (login, checkout, pricing API) hardest; cache public pages at the CDN.
- Honeypots and canary data catch naive bots at near-zero false-positive cost.
- Credential stuffing: breached-password screening, MFA/passkeys, per-account velocity limits.
- Measure human harm (false positives, conversion holdout) alongside bot suppression; raise attacker cost above resale value.
