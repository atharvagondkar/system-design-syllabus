---
title: Security and abuse pass for any design
group: 16 · Case playbooks & pattern recognition
order: 317
---
# Security and abuse pass for any design

## Definition
A security and abuse pass is a structured review layered onto any design: authentication (who is calling), authorisation (what they may do), data protection (encryption, minimisation, retention), and abuse resistance (rate limits, fraud, spam, scraping, denial of service). It uses threat modelling — assets, entry points, trust boundaries, attacker goals, often organised with STRIDE — to spend controls where risk concentrates instead of sprinkling generic "use HTTPS and JWT" over the diagram.

## Intuition
Every public endpoint is an invitation to strangers with scripts. Attackers optimise for the cheapest path: credential stuffing against login, ID enumeration against object URLs, quota exhaustion against expensive endpoints, and social engineering against recovery flows. The pass asks, for each surface, "what does abuse cost us, what does it earn them, and what raises their cost above their profit?"

## Diagram

```
[Design] --> [AuthN] [AuthZ] [Data protection] [Abuse: rate/fraud/spam]
                    |  threat-model each entry point
                    v
             [Controls + residual risk]
```

## How it works / Formal theory
Walk the request path. Edge: TLS everywhere, WAF/bot management, DDoS absorption (anycast CDN), request size and rate limits per IP/account/API key. Identity: OAuth 2.1/OIDC for user auth, short-lived access tokens with rotating refresh tokens, MFA/passkeys for sensitive actions, password hashing with Argon2/bcrypt, breached-password screening, login throttling and credential-stuffing defences. Authorisation: server-side checks on every object access (preventing IDOR/BOLA — the most common API flaw), least-privilege roles, scoped API keys, and tenant isolation enforced in the data layer, not just the UI.

Data: encryption in transit and at rest, field-level encryption/tokenisation for payment and health data, secrets in a manager with rotation, PII minimisation and retention/deletion pipelines, audit logs that are append-only and tamper-evident. Abuse economics:

```
cost to attacker per attempt vs value per success -> set rate limits/friction
token bucket per identity + per IP + per device signal (layered limits)
expensive endpoints (search, export, LLM calls): quotas, CAPTCHA/step-up, pricing
```

Application flaws: injection (parameterised queries), SSRF (allowlist outbound, block metadata endpoints), XSS/CSRF (output encoding, SameSite, tokens), unsafe deserialisation, and dependency/supply-chain risk (pinned versions, scanning, SBOM). Privacy and compliance (GDPR-style rights, data residency) shape storage placement and deletion design. Incident readiness: detection (anomaly alerts on auth and egress), revocation (kill tokens/keys fast), and forensics (immutable logs with synchronised clocks).

## Worked example
Hypothetical file-sharing design pass: upload endpoint gets per-account quota, file-type allowlist, malware scanning in quarantine before sharing, and signed expiring URLs for download so links are not permanent bearer secrets. Sharing checks authorisation server-side on every fetch; object IDs are unguessable (128-bit random) but that is defence in depth, not the control. Public links are rate-limited and revocable; download counters alert on scraping patterns. Admin actions require MFA and write audit records. A threat-model row: "attacker enumerates share IDs" → unguessable IDs + rate limit + alerting; residual risk accepted and documented. Each control maps to a named threat, not a checklist recital.

Security logging and detection close the pass: authentication anomalies, authorisation denials, egress spikes, and admin actions feed alerts with owners and runbooks, because controls without detection only delay an attacker who will eventually find a gap somewhere in the surface.

## Comparisons & trade-offs
| Threat | Control | Cost/friction | Notes |
|---|---|---|---|
| Credential stuffing | throttling, breached-pw screening, MFA | login friction | passkeys remove password value |
| IDOR / broken access control | server-side per-object authz | engineering discipline | test with cross-tenant cases |
| Scraping | rate limits, bot detection, pricing | false positives | protect expensive endpoints first |
| DDoS | anycast CDN, autoscale, shedding | spend during attack | cache absorbs read floods |
| Injection / SSRF | parameterisation, egress allowlist | low | block cloud metadata IP |
| Token theft | short TTL, rotation, binding | refresh complexity | revoke fast on anomaly |
| Insider / admin abuse | least privilege, audit, approvals | process overhead | break-glass with logging |
| Data breach impact | minimisation, encryption, tokenisation | key management | less data = less harm |

## Failure modes & traps
Authorisation checked in the client or only on list endpoints while direct object fetch skips it. Rate limits keyed only on IP, defeated by botnets, or only on account, defeated by Sybil signups — layer signals. Secrets in code/config repos; long-lived tokens that cannot be revoked. Error messages leaking existence of accounts or objects, enabling enumeration. Logging sensitive payloads into analytics, creating a second breach surface. Security controls with no alerting: a WAF rule nobody monitors is a hope. Finally, treating abuse as purely technical when pricing, quotas, and product design (e.g. delayed payouts) change attacker economics more.

## Interview follow-ups
**Q: How do you stop account takeover?** A: MFA/passkeys, breached-password screening, login velocity limits, device signals, step-up on risky sessions, fast revocation.
**Q: Multi-tenant data isolation?** A: Tenant ID in every query enforced by data layer/row-level security, cross-tenant tests, per-tenant keys for sensitive data.
**Q: Public API abuse?** A: Keys with scopes and quotas, layered rate limits, bot management, pricing for expensive operations, anomaly alerts.
**Q: Secrets management?** A: Central manager, short-lived credentials, rotation, no secrets in code or images, audit access.
**Q: Breach happens anyway — design for it?** A: Minimise and tokenise data, segment networks, immutable audit logs, rehearsed revocation and notification runbook.

## Deep dive — derivations, edge cases and decision rules

Abuse controls can be sized from attacker throughput and secret entropy. Suppose a bearer code has $H$ unpredictable bits and an attacker can test $r$ guesses per second against $N$ valid codes. For small probabilities, the chance of at least one hit over $t$ seconds is approximately

$$P(\text{hit})\approx 1-\exp\left(-\frac{Nrt}{2^H}\right)\approx\frac{Nrt}{2^H}$$

The $N$ term is routinely forgotten: a code that looks safe for one account may be weak across millions of live codes. Rate limiting reduces $r$, expiry reduces $t$, and longer codes raise $H$ exponentially. Detection changes the equation only when alerts trigger revocation before expected time-to-hit, $2^H/(Nr)$, has elapsed. Controls should therefore be compared by which variable they move and at what user friction, rather than accumulated as a generic checklist.

Take a hypothetical gift-card balance checker, distinct from file sharing. Cards carry a $10$-digit numeric code, so $H\approx33.2$ bits, and $4$ million cards are active. A distributed attacker testing $20{,}000$ codes per second has an expected first hit after $2^{33.2}/(4\times10^6\times20{,}000)\approx128$ seconds. Even throttling the whole endpoint to $2{,}000$ guesses per second merely stretches that to about $21$ minutes, while harming legitimate holiday traffic. Extending the secret portion to $16$ digits raises $H$ to roughly $53$ bits and expected time at the original rate to about $5.8$ years. Sensitivity is dominated by live-code count: a promotion that doubles active cards halves time-to-hit, whereas halving attacker rate only doubles it. The design answer is a long random secret, a separate non-secret card identifier, progressive friction after failures, and no balance disclosure before stronger proof of possession.

Several edge cases bypass neat entropy maths. Codes generated from timestamps, sequential stock ranges, or a weak random source have far less entropy than their length suggests. Error timing, distinct messages for "unknown card" versus "wrong PIN", and partial-balance responses create oracles. Attackers may exploit support-desk resets, partner APIs with weaker limits, or cached authorisation after a card is frozen. Conversely, aggressive IP blocking can lock out a shopping centre behind carrier-grade NAT, and CAPTCHA challenges can exclude legitimate assistive-technology users. Fraud controls also create privacy risk if device fingerprints and failed-attempt histories are retained indefinitely.

Use explicit thresholds. If $Nrt/2^H$ exceeds the accepted loss probability for the code lifetime, then lengthen the secret or shorten validity; do not rely on obscurity. If failures cluster by card prefix, device, or ASN while successes stay flat, then step up friction for that cohort instead of throttling everyone. If an endpoint reveals whether an object exists, then return indistinguishable responses and equalise obvious timing paths. If a partner cannot enforce equivalent limits, then give that partner scoped credentials, lower quotas, and separate revocation. If support can override a control, then require dual approval, record the reason, and alert on override velocity.

Measure control effectiveness with canary secrets and synthetic abuse, not only blocked-request counts. Plant gift cards with known codes in partner feeds and support tools; any balance check against a canary that was never issued reveals leakage or enumeration. Track failed attempts per successful redemption, distinct codes tried per device, and time between first failure burst and revocation. In the hypothetical, if defenders detect enumeration after $5$ minutes at $20{,}000$ guesses per second, the attacker has already tried $6$ million codes against $4$ million active cards in a $10^{10}$ space, giving an expected $2{,}400$ hits before response. That arithmetic shows detection cannot rescue a short secret. With a $16$-digit secret, the same burst has expected hits near $6\times10^6\times4\times10^6/10^{16}=0.0024$, so alerting becomes a useful second layer. Report these expected-hit numbers beside friction metrics such as challenge completion rate, because a control that stops fraud by stopping customers is not a win.

### Sources
- [OWASP API security](https://owasp.org/API-Security/editions/2023/en/0x11-t10/)
- [NIST digital identity](https://pages.nist.gov/800-63-3/sp800-63b.html)

## Cheat sheet
- Threat-model per surface: asset, entry point, attacker profit, control, residual risk.
- Server-side per-object authorisation; IDOR is the classic API failure.
- Layered rate limits (IP + account + device); quotas on expensive endpoints.
- Short-lived rotating tokens, MFA/passkeys, Argon2/bcrypt, breached-password screening.
- Minimise, encrypt, tokenise; append-only audit; rehearse revocation.
