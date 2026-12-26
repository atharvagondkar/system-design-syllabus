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

## Cheat sheet

- Limit by account + IP + device + global velocity; graduate friction.
- Stuffing/spraying evade per-account limits — match controls to attack shape.
- Identical responses/timing prevent account enumeration.
- MFA codes: attempt caps + expiry; push needs number matching.
- Breached-password screening + MFA make stolen passwords insufficient.
