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

## Cheat sheet

- Session = opaque ID + server state: revocable, lookup per request.
- JWT = signed claims: stateless verify, payload readable, expiry is revocation.
- Access tokens 5–15 min; refresh rotating + reuse detection + revocable.
- Validate signature, exp, iss, aud; pin algorithms; publish JWKS for asymmetric.
- HttpOnly/Secure/SameSite cookies; step-up MFA for sensitive actions.
