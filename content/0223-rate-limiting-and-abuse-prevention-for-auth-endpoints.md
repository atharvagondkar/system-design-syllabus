---
title: Rate limiting and abuse prevention for auth endpoints
group: 11 · Security & privacy
order: 223
---
# Rate limiting and abuse prevention for auth endpoints

## Definition

Auth endpoints — login, password reset, MFA verification, account recovery — are the most attacked surface of any system, targeted by credential stuffing, password spraying, brute force, and enumeration. Rate limiting and abuse prevention layer controls by account, IP, device, and behaviour: progressive delays, CAPTCHA or proof-of-work challenges, breached-password screening, anomaly detection, and lockout policies designed so attackers are throttled without handing them a denial-of-service weapon against legitimate users' accounts.

## Intuition

The login form is a door that the whole internet can knock on, billions of times, with keys stolen from other buildings. Defending it is a classification problem under adversarial adaptation: block too little and accounts fall; block too aggressively and attackers lock out your users or your controls punish travellers and shared NATs. The craft is graduated friction — invisible for normal users, escalating for suspicious patterns — rather than a single hard wall.

## Diagram

```
[Login attempts] --> [Rate limit + risk signals] --> [Allow]
                          | stuffing / brute force
                          v
                    [Challenge / delay / block + alert]
```

## How it works / Formal theory

Attack shapes differ and controls must match. Credential stuffing tries leaked username-password pairs at scale, succeeding wherever passwords were reused; defence is breached-password screening, MFA, and detecting stuffing patterns (many accounts, few attempts each, distributed IPs, headless fingerprints). Password spraying tries a few common passwords across many accounts to stay under per-account limits; defence is per-IP and global velocity checks plus common-password bans. Brute force hammers one account; per-account progressive delay and lockout answer it — with care, since hard lockout lets attackers deny service to victims, favouring delays, CAPTCHA, and step-up verification over outright refusal.

```
limits by: account, IP, device fingerprint, ASN, global endpoint velocity
graduated response: delay → CAPTCHA/proof-of-work → MFA step-up → temporary block
enumeration defence: identical responses/timing for exists vs not-exists
```

Enumeration resistance matters across login, signup, and reset: identical messages, comparable timing, and reset emails that do not confirm account existence to the requester. Recovery flows are authentication too — reset tokens are single-use, short-lived, hashed at rest, and requesting a reset must not invalidate the current password until used, else attackers lock users out by spamming resets. MFA endpoints need their own limits: six-digit codes have only a million possibilities, so attempt caps and expiry are non-negotiable, and push-MFA needs number matching against fatigue attacks.

Signals compound: device reputation, impossible travel, bot fingerprints, and risk scoring step friction up or down. Metrics watch attack success rate, challenge solve rates, and legitimate-user friction, because a control that stops attackers by stopping customers has failed commercially.

## Worked example

Hypothetical: a streaming service sees login attempts jump from 50,000 to 4 million per hour overnight, success rate 0.1% — a stuffing run using a fresh breach corpus. Per-account limits barely engage since each account gets one or two tries. Defences that work: global velocity anomaly triggers CAPTCHA for high-risk fingerprints, breached-password screening had already forced resets for known-compromised passwords at next login, and MFA-protected accounts shrug off correct passwords entirely. Legitimate users on known devices see no change. The attack burns botnet capacity for a handful of accounts, which anomaly detection flags for forced reset — economics, not absolutes, ended the campaign.

Defence telemetry needs its own pipeline: login attempt logs with outcome, risk signals, and challenge results, retained long enough to spot slow campaigns and to support account-recovery disputes. Attackers adapt to controls within days, so detection rules and thresholds require continuous tuning against observed traffic, ideally with a named owner. Customer-support tooling must see the same risk picture, because attackers who fail online pivot to social-engineering recovery through support channels — the human endpoint needs rate limits and verification discipline too.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Per-account lockout only | Stops naive brute force; simple | Spraying/stuffing evade it; attackers DoS victims via lockout |
| Layered velocity limits (IP/device/global) | Matches stuffing and spraying shapes | Shared NATs and travel cause false friction; needs tuning |
| CAPTCHA / proof-of-work challenges | Raises attacker cost per attempt; graduated | Accessibility and UX cost; solver farms exist |
| MFA/passkeys + breach screening | Correct stolen password becomes insufficient | Enrolment friction; recovery flows become the weak link |

## Failure modes & traps

- Hard account lockout that attackers weaponise to deny service to targeted users.
- Login/reset responses revealing whether an account exists, feeding enumeration for targeted attacks.
- Unlimited MFA code attempts against a six-digit space, making brute force arithmetic, not luck.
- Reset tokens long-lived, reusable, or stored plaintext, turning email compromise into permanent access.
- Rate limits keyed only on IP, defeated by residential proxy botnets rotating addresses.
- Push MFA without number matching, letting attackers fatigue users into approving fraudulent prompts.

## Interview follow-ups

**Q1. Stuffing vs spraying vs brute force?** Stuffing: leaked pairs across accounts. Spraying: few common passwords across many accounts. Brute force: many guesses on one account. Each needs matched controls.

**Q2. Why not hard-lock accounts after failures?** Attackers then lock out victims at will; progressive delay, challenges, and step-up verification throttle without handing over a DoS lever.

**Q3. How do you stop enumeration?** Identical responses and timing for existing and non-existing accounts across login, signup, and reset flows.

**Q4. What makes recovery flows safe?** Single-use short-lived hashed tokens, no password invalidation until use, rate limits, and notifications to the account holder.

## Deep dive — derivations, edge cases and decision rules

**Guessing budgets.** Auth defence is applied probability. A six-digit MFA code has $10^6$ possibilities; allowing $k$ attempts per code gives success probability $k/10^6$ per code, so $k=5$ yields $5 \times 10^{-6}$ — but if codes regenerate every 30 seconds and attempts are not capped across regenerations, an attacker making $r$ attempts/second accumulates success probability over time $T$ of roughly $1 - e^{-rT/10^6}$. At $r = 100$/second sustained for a day, that exponent is $8.64$, meaning near-certain success; the cap must bind to the account and time window, not to each code instance. Credential stuffing obeys a different equation: expected takeovers equal attempts times password-reuse rate times the fraction without MFA:

$$E[\text{takeovers}] = A \cdot \rho_{\text{reuse}} \cdot (1 - f_{\text{MFA}}) \cdot (1 - f_{\text{screened}})$$

With $A = 10^7$ stuffed pairs, reuse $\rho = 0.005$ for the targeted service, and no other controls, expect about 50,000 valid passwords — the attack succeeds by arithmetic, not cleverness, which is why breached-password screening (raising $f_{\text{screened}}$) and MFA coverage are multiplicative defences while per-IP limits merely reshape $A$'s distribution. Token-bucket design follows the same logic: a bucket refilling at rate $r$ with burst $b$ bounds sustained attempts per identity to $r$, so choosing $r$ is choosing the attacker's guessing budget per day, and it should be set from the equations above rather than copied from a blog post.

**Second example (hypothetical).** A hypothetical airline loyalty programme with 9 million accounts sees 300,000 login attempts/hour baseline. Attackers spray 4 common passwords across accounts from 60,000 residential IPs, 5 attempts per IP per hour: per-IP limits set at 20/hour never trigger, and per-account limits see at most 4 failures. If 0.3% of accounts use one of those passwords, expected compromises are about 27,000 accounts unless common-password bans and breached-corpus screening already forced changes. Global velocity detection — total failures tripling while success rate halves — plus device-fingerprint challenges on the spray pattern cut effective attempts by, say, 90%, reducing expected compromises to about 2,700, and MFA on point-redemption blocks the monetisation step. Sensitivity check: doubling the spray to 8 passwords roughly doubles expected compromises (the password distribution's head is fat), while halving challenge friction so only half the spray is challenged leaves about 13,500 — detection coverage matters more than challenge strength once triggered.

**Edge cases beyond the usual list.** IPv6 gives attackers effectively unlimited source addresses within a /64, so limits must aggregate by prefix and ASN, not single addresses. Carrier-grade NAT and corporate egress concentrate thousands of legitimate users behind one IP, so aggressive per-IP blocking punishes exactly your best customers. Low-and-slow attacks spread attempts over weeks to stay under velocity windows, requiring long-retention attempt analytics. Password-reset email bombing turns your infrastructure into a harassment tool and can bury a genuine reset; cap resets per account and per requester. CAPTCHA challenges exclude some users with disabilities, so accessible alternatives are a correctness requirement, not polish. Hash-cost timing differences between existing and non-existing accounts reintroduce enumeration through response latency.

**Decision rules.** If attempts concentrate on few accounts, then apply per-account progressive delay, because that is brute force. If attempts spread thinly across many accounts, then use global velocity and fingerprint challenges, because per-account limits will never engage. If a password appears in breach corpora, then force reset at next successful login, because reuse arithmetic guarantees eventual stuffing success. If lockout is proposed, then prefer delay plus step-up verification, because hard lockout hands attackers a denial-of-service lever against named victims.

### Sources
- [OWASP Authentication Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html)
- [NIST SP 800-63B: rate limiting and throttling](https://pages.nist.gov/800-63-3/sp800-63b.html)

## Cheat sheet

- Limit by account + IP + device + global velocity; graduate friction.
- Stuffing/spraying evade per-account limits — match controls to attack shape.
- Identical responses/timing prevent account enumeration.
- MFA codes: attempt caps + expiry; push needs number matching.
- Breached-password screening + MFA make stolen passwords insufficient.
