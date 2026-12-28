---
title: Sessions vs JWT: revocation, storage, expiry
group: 11 · Security & privacy
order: 218
---
# Sessions vs JWT: revocation, storage, expiry

## Definition

Server-side sessions store authentication state on the server, identified by an opaque random session ID in a cookie; JWTs (JSON Web Tokens) carry signed claims in the token itself, verified statelessly by any service holding the key. The trade-off is revocation and control versus statelessness and scale: sessions can be killed instantly and keep data server-side, while JWTs avoid a lookup per request and travel well across services and domains, but a stolen or stale JWT remains valid until expiry unless extra revocation machinery reintroduces the state it avoided.

## Intuition

A session ID is a coat-check ticket: worthless alone, and the venue can refuse it any time. A JWT is a stamped wristband: any door can verify the stamp without phoning the office, but once issued it works until it expires, even if the wearer is ejected. Most real systems blend them — short-lived access tokens for stateless verification, refresh tokens or server sessions for control — because the pure forms each surrender something important.

## Diagram

```
Session: [Browser cookie: opaque ID] --> [Server session store]
JWT:     [Browser: signed token] -----> [Verify signature, no lookup]
         revocation: sessions instant; JWT needs denylist/short expiry
```

## How it works / Formal theory

Session mechanics: on login, generate a high-entropy ID (≥128 bits), store session data server-side (Redis, database) with idle and absolute expiry, set an HttpOnly, Secure, SameSite cookie. Revocation is deletion; concurrent-session limits, device lists, and instant logout fall out naturally. Cost is a store lookup per request, mitigated by in-memory caches and the fact that the lookup is small and fast.

JWT mechanics: header.payload.signature, signed with HMAC (shared secret) or asymmetric keys (RS256/ES256, verifiable via published JWKS). Claims include subject, issuer, audience, expiry, and scopes. Verification checks signature, expiry, issuer, and audience — skipping audience or accepting alg=none are classic vulnerabilities. Payload is base64, not encrypted: never put secrets in it.

```
access token lifetime: 5–15 min typical; refresh token: days, rotating, revocable
session idle timeout 30 min; absolute cap hours–days by risk
revocation options for JWT: denylist (state returns), short expiry, token version claim
```

Storage location shapes XSS/CSRF exposure: HttpOnly cookies resist token theft via XSS but need CSRF defences (SameSite, tokens); localStorage tokens are XSS-readable but CSRF-immune. Refresh-token rotation with reuse detection catches theft: if an old refresh token reappears, revoke the family. For APIs and service-to-service, short-lived JWTs with scopes are standard; for browser apps, server sessions or BFF-pattern token handling usually give the best control-to-complexity ratio.

## Worked example

Hypothetical: a fintech app issues 15-minute JWT access tokens plus rotating 30-day refresh tokens stored server-side. When a user reports a stolen phone, support revokes the refresh family: the thief's access token works for at most 15 more minutes, then refresh fails and the session dies — acceptable for browsing, but payout actions additionally require step-up MFA, closing the window that matters. Contrast 24-hour JWTs with no revocation: the stolen token is a day-long master key. Contrast pure sessions: instant kill, but every microservice must consult the session store, adding a shared dependency the team avoided by blending.

Token and session lifetimes should follow risk, not convenience: banking sessions idle out in minutes, consumer media sessions persist for weeks, and the difference is a product-security negotiation informed by fraud data. Device binding — tying refresh tokens to a device key or fingerprint — raises the cost of token export, while concurrent-session visibility lets users revoke devices they no longer recognise. Metrics on session age at sensitive actions help tune step-up thresholds so friction lands where account-takeover risk actually concentrates.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Server sessions | Instant revocation, server-side data, mature browser pattern | Store lookup per request; shared dependency across services |
| Long-lived JWT only | Fully stateless, simple verification anywhere | No revocation; stolen token valid till expiry; stale claims |
| Short JWT + rotating refresh | Stateless hot path, revocable at refresh, theft detection | More moving parts; refresh endpoint is critical infrastructure |
| BFF pattern (tokens server-side) | Browser holds only session cookie; tokens never exposed | Extra backend component per client type |

## Failure modes & traps

- Putting sensitive data in JWT payloads, forgetting base64 is encoding, not encryption.
- Accepting alg=none or confusing HMAC/RSA keys, letting attackers forge tokens with the public key as HMAC secret.
- Skipping audience/issuer validation, accepting tokens minted for another service or environment.
- Storing tokens in localStorage on an XSS-prone app, handing session theft to any injected script.
- Long-lived access tokens chosen to avoid refresh logic, converting theft into durable access.
- No rotation or reuse detection on refresh tokens, so a stolen one works silently for its full lifetime.

## Interview follow-ups

**Q1. When are server sessions better?** Browser apps needing instant revocation, device management, and server-side state, where a fast store lookup per request is cheap.

**Q2. How do you revoke a JWT?** You mostly wait for short expiry; denylists or token-version checks reintroduce state, which is why access tokens stay minutes-lived.

**Q3. Where should browser tokens live?** HttpOnly Secure SameSite cookies, or behind a BFF; localStorage exposes tokens to any XSS.

**Q4. Why rotate refresh tokens?** Each use issues a new token and invalidates the old; reuse of an old one signals theft and triggers family revocation.

## Deep dive — derivations, edge cases and decision rules

**Sizing the state you were avoiding.** A server session store is rarely the bottleneck people fear. By Little's law, concurrent lookups $L = \lambda W$; at $\lambda = 60{,}000$ requests/second with a $W = 0.4$ ms Redis lookup, only about 24 lookups are in flight, trivially parallel. Memory is equally modest: 8 million active sessions at 300 bytes of serialised state plus overhead, say 600 bytes effective, is roughly 4.8 GB before replication. The real cost is coupling: every service depends on store availability and cross-region replication lag. JWT verification inverts the cost — signature checking is local, perhaps 20–80 microseconds for ES256 — but revocation exposure becomes a time integral. If tokens live $T$ minutes and theft is detected uniformly within the window, expected remaining misuse is:

$$E[\text{misuse window}] = \int_0^T \frac{T-t}{T}\,dt = \frac{T}{2}$$

So a 15-minute access token yields about 7.5 expected minutes of post-detection misuse unless a denylist or token-version check reintroduces state. Shortening $T$ is not free either: refresh traffic scales as $\lambda_{\text{refresh}} \approx \frac{\text{active users}}{T}$, so halving $T$ doubles refresh load and doubles the chance a refresh outage logs everyone out. The design variable is therefore not "stateless or not" but where on the exposure-versus-coupling curve each action class sits; reads can tolerate $T/2$ exposure, payout changes cannot, which is precisely what step-up checks exploit.

**Second example (hypothetical).** A hypothetical consumer media service has 2 million daily users, averaging 90 API calls each, i.e. about 2,083 requests/second average and perhaps 12,000/second at peak. With server sessions, peak lookup concurrency at 0.5 ms is about 6 in flight; a small replicated Redis cluster is bored. With 60-minute JWTs and no revocation, a stolen token's expected remaining life is 30 minutes — acceptable for watching video, unacceptable for changing the account email, so that one action demands re-authentication. Sensitivity check: doubling token life to 120 minutes halves refresh traffic but doubles expected misuse to 60 minutes, while halving it to 30 minutes doubles refresh calls to roughly 1,111/second average (2 million users refreshing twice hourly), still modest. The binding constraint is not throughput at all; it is how long a hijacked account can alter recovery settings, which argues for action-tiered freshness rather than a global lifetime.

**Edge cases beyond the usual list.** Concurrent browser tabs racing refresh-token rotation can trigger false reuse detection and log out legitimate users unless rotation has a short grace window for the immediately previous token. Cookie tossing from a compromised subdomain can plant session cookies for the parent domain if `Domain` attributes are loose. Clock skew between issuers and verifiers silently extends or truncates JWT validity, so `exp` checks need a small, explicit leeway, not library defaults nobody chose. Session fixation survives login if the ID is not rotated at authentication and at privilege escalation. Key rotation for JWT signing needs overlapping JWKS publication: publish the new key before signing with it, retire the old only after the longest token lifetime, or valid tokens fail verification fleet-wide.

**Decision rules.** If instant revocation, device lists, or concurrent-session limits are product requirements, then choose server sessions or a BFF, because bolting a denylist onto JWTs rebuilds sessions badly. If many independent services must verify without a shared store, then choose short-lived JWTs and accept $T/2$ exposure for low-risk actions only. If the client is a browser, then keep tokens out of localStorage, because any XSS becomes durable token theft. If refresh tokens exist, then rotate them with reuse detection and family revocation, because an unrotated refresh token is just a long-lived password.

### Sources
- [RFC 7519: JSON Web Token](https://www.rfc-editor.org/rfc/rfc7519.html)
- [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)

## Cheat sheet

- Session = opaque ID + server state: revocable, lookup per request.
- JWT = signed claims: stateless verify, payload readable, expiry is revocation.
- Access tokens 5–15 min; refresh rotating + reuse detection + revocable.
- Validate signature, exp, iss, aud; pin algorithms; publish JWKS for asymmetric.
- HttpOnly/Secure/SameSite cookies; step-up MFA for sensitive actions.
