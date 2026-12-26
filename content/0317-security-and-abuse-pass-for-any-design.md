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

## Cheat sheet
- Threat-model per surface: asset, entry point, attacker profit, control, residual risk.
- Server-side per-object authorisation; IDOR is the classic API failure.
- Layered rate limits (IP + account + device); quotas on expensive endpoints.
- Short-lived rotating tokens, MFA/passkeys, Argon2/bcrypt, breached-password screening.
- Minimise, encrypt, tokenise; append-only audit; rehearse revocation.
