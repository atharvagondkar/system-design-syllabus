---
title: OAuth 2.0 and OIDC flows
group: 11 · Security & privacy
order: 219
---
# OAuth 2.0 and OIDC flows

## Definition

OAuth 2.0 is an authorisation framework letting a user grant an application limited access to resources without sharing credentials, via access tokens issued by an authorisation server. OpenID Connect (OIDC) layers authentication on top: an ID token (JWT) attesting who logged in, plus a userinfo endpoint. The distinction matters because OAuth alone was not designed to prove identity, and using an access token as a login proof is a classic vulnerability. Flows differ by client type: authorization code with PKCE for user-facing apps, client credentials for service-to-service, device flow for input-constrained devices.

## Intuition

OAuth is the valet key: it starts the car and opens the boot but not the glovebox, and it can be revoked without changing the locks. The user never hands over the master key (password); instead the authorisation server issues scoped, expiring tokens. OIDC adds the driver's licence check — a signed statement of who presented themselves — so 'log in with X' rests on identity proof, not merely on holding a valet key someone else may have issued.

## Diagram

```
[User] --> [Authorisation server: login + consent] --> [Auth code]
[Client] --code + PKCE verifier--> [Token endpoint] --> [Access token]
[Client] --access token--> [API]      [ID token: identity, for client]
```

## How it works / Formal theory

Authorization code flow with PKCE: the app redirects the user to the authorisation server, which authenticates them and returns a short-lived code; the app exchanges code plus a PKCE verifier (hash of a secret it generated) for tokens over a back channel. PKCE prevents code interception, making the flow safe for mobile and SPA clients without client secrets. Access tokens (minutes to an hour) call APIs with scopes; refresh tokens (rotating) obtain new access tokens; ID tokens carry identity claims for the client, never sent to APIs as credentials.

```
authorize → code (single-use, ~1 min) → token exchange + PKCE verifier
access token: scoped, short-lived, for APIs
ID token: identity claims for the client only; validate iss/aud/exp/nonce
refresh token: rotating, reuse detection, revocable
```

Client credentials flow serves machine-to-machine calls with no user: the service authenticates itself and receives a scoped token. Device flow shows a code the user enters on a second device, for TVs and CLIs. The implicit flow and resource-owner password flow are deprecated — tokens in URLs and password sharing respectively. Scopes and consent screens bound what apps may do; least-privilege scopes plus audience-restricted tokens limit blast radius when a token leaks.

Security essentials: exact redirect URI matching, state parameter against CSRF, nonce binding ID tokens to the request, TLS everywhere, and token storage discipline matching the client type. Federation value compounds: one strong identity provider with MFA and anomaly detection protects every connected application.

## Worked example

Hypothetical: a fitness app wants to read a user's calendar to schedule workouts. With OAuth, the user approves a read-only calendar scope at the identity provider; the app receives a 1-hour access token and rotating refresh token, never the password. Revoking access in account settings kills the refresh token instantly. The app also uses OIDC ID token claims to know which account logged in, validating issuer, audience, and nonce. If the app had instead collected the user's password — the deprecated pattern — a breach of the fitness app would compromise the user's email, calendar, and every reused-password account. Scoped delegation contained the risk to read-only calendar access.

Token lifetimes and scope design carry the same least-privilege discipline as any credential: access tokens measured in minutes, scopes split by read versus write and by resource, and consent screens written in language users can actually evaluate. Refresh-token family revocation, sender-constrained tokens (DPoP or mTLS-bound) for high-value APIs, and continuous access evaluation — revoking sessions when risk signals change mid-lifetime — represent the current hardening frontier. Federation metadata, key rotation via JWKS, and issuer validation must be automated, because manual trust configuration drifts into vulnerability.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Authorization code + PKCE | Secure for web/mobile/SPA; code interception prevented | Redirect dance complexity; needs exact URI registration |
| Client credentials | Clean service-to-service auth, no user involved | No user context; service identity must be protected (mTLS/keys) |
| Device flow | Works for TVs/CLIs without browsers | Code entry UX friction; phishing via device codes to watch |
| Implicit / password flows (deprecated) | Historically simple | Tokens exposed in URLs; password sharing; do not use |

## Failure modes & traps

- Using an OAuth access token as proof of login identity instead of validating an OIDC ID token.
- Loose redirect URI matching (wildcards, open redirects) letting attackers steal authorization codes.
- Missing state parameter, enabling login CSRF that binds a victim's session to an attacker's account.
- Over-broad scopes requested 'just in case', so a leaked token grants far more than the feature needed.
- ID tokens sent to APIs as bearer credentials, confusing identity proof with authorisation.
- Refresh tokens without rotation or reuse detection, giving silent long-lived access after theft.

## Interview follow-ups

**Q1. OAuth vs OIDC in one line?** OAuth delegates scoped API access via access tokens; OIDC adds authenticated identity via ID tokens — login needs OIDC.

**Q2. Why PKCE?** It binds the authorization code to the client that requested it via a hashed secret, preventing intercepted codes being exchanged by attackers.

**Q3. Which flow for service-to-service?** Client credentials with scoped tokens, ideally backed by mTLS or signed assertions for client authentication.

**Q4. What do scopes and audience each bound?** Scopes bound permitted actions; audience binds which API may accept the token — both limit leaked-token blast radius.

## Deep dive — derivations, edge cases and decision rules

**Why PKCE and short codes work.** The authorization code is a bearer artefact briefly exposed through redirects, browser history, and logs, so its security rests on lifetime, single use, and binding. PKCE binds it to a secret: the client sends $\text{code\_challenge} = \text{BASE64URL}(\text{SHA256}(\text{code\_verifier}))$ and later proves possession of the verifier. A verifier of 43–128 characters from a 66-character alphabet carries at least $43 \log_2 66 \approx 260$ bits before hashing, so an interceptor who steals the code faces a preimage problem, not a guessing problem:

$$P(\text{forge verifier}) \approx \frac{q}{2^{256}} \quad \text{for } q \text{ offline hash attempts}$$

Even $q = 10^{18}$ attempts leaves success probability near $10^{-59}$. Contrast the code itself: if it were only, say, 8 decimal digits with a 10-minute life and no rate limit, $10^8$ possibilities is brute-forceable; real codes are long, single-use, and expire in about a minute, making online guessing negligible and replay detectable. Scope and audience bound the other dimension: expected damage from a leaked access token scales with $\text{scope breadth} \times \text{remaining lifetime} \times \text{number of accepting APIs}$, so audience restriction divides the last term to one API and short lifetimes shrink the middle term. OIDC's `nonce` and `state` close distinct holes — `state` binds the response to the browser session that started the flow (login CSRF), `nonce` binds the ID token to the authentication request (replay/substitution) — and omitting either leaves a hole the other cannot cover.

**Second example (hypothetical).** A hypothetical account-aggregation app reads bank balances via OAuth with a read-only scope, 10-minute access tokens, and rotating refresh tokens. Suppose 500,000 users connect, each refreshing every 10 minutes while active, but only 5% are active in a given hour: refresh load is about $25{,}000/600 \approx 42$ requests/second, trivial. If an access token leaks from a log, worst-case exposure is 10 minutes of read-only balance access for one user at one audience. Sensitivity check: extending access-token life to 24 hours cuts refresh traffic 144-fold — saving almost nothing, since 42/second was already negligible — while multiplying worst-case leak exposure 144-fold to a full day. Halving scope from read-write to read-only, by contrast, removes the catastrophic tail entirely. The arithmetic consistently favours short lifetimes and narrow scopes because refresh infrastructure is cheap relative to breach impact.

**Edge cases beyond the usual list.** Mix-up attacks exploit clients talking to multiple authorisation servers, tricking them into sending a code to the wrong issuer; issuer identification in the response and strict per-issuer configuration prevent it. Consent phishing needs no technical flaw: a malicious app with a plausible name requests broad scopes and users approve, so verified-app programmes and scope warnings matter. Token substitution occurs when an attacker injects their own ID token into a victim's session, binding the victim's account to the attacker's identity at a relying party. Device-flow phishing social-engineers users into entering attacker-generated codes. Pushed authorization requests (PAR) and sender-constrained tokens (DPoP, mTLS-bound) harden the request and token-binding layers respectively when assurance demands rise.

**Decision rules.** If the client cannot keep a secret (mobile, SPA, desktop), then use authorization code with PKCE and no client secret, because embedded secrets are extractable. If there is no user, then use client credentials with mTLS or signed assertions, because a shared secret alone is the weakest client authentication. If you need login, then validate an OIDC ID token's issuer, audience, expiry, and nonce, because an access token proves delegation, not identity. If a token can move money or change recovery settings, then sender-constrain it, because bearer tokens make any leak instantly usable.

### Sources
- [RFC 7636: Proof Key for Code Exchange (PKCE)](https://www.rfc-editor.org/rfc/rfc7636.html)
- [OpenID Connect Core 1.0 specification](https://openid.net/specs/openid-connect-core-1_0.html)

## Cheat sheet

- Authorization code + PKCE for user apps; client credentials for services; device flow for TVs/CLIs.
- Access token → APIs; ID token → client identity only; refresh rotates.
- Exact redirect URIs, state for CSRF, nonce for ID-token binding.
- Least-privilege scopes + audience restriction on every token.
- Implicit and password flows are deprecated — never collect user passwords.
