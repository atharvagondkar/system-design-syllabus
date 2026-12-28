---
title: Authentication vs authorisation
group: 11 · Security & privacy
order: 217
---
# Authentication vs authorisation

## Definition

Authentication verifies who a principal is — proving identity via passwords, tokens, biometrics, or certificates. Authorisation decides what that authenticated principal may do — which resources, actions, and data scopes are permitted. The distinction is foundational because the mechanisms, failure modes, and audit questions differ: authentication failures let strangers in, authorisation failures let legitimate users exceed their bounds, and the second is historically the more exploited class in web applications, typically as broken access control where changing an ID in a request exposes another user's data.

## Intuition

Authentication is showing ID at the door; authorisation is which rooms your badge opens. Confusing them produces systems that carefully verify identity at login and then trust any logged-in user to fetch any record by guessing its identifier. Every request needs both answers, freshly: who is asking, and are they allowed to do this specific thing to this specific resource? The second question, asked per object, is where real security lives.

## Diagram

```
[User] --credentials--> [Authentication: who are you?] --> [Identity]
[Identity] --> [Authorisation: may you do this?] --> [Allow / deny]
```

## How it works / Formal theory

Authentication factors combine something known (password), held (device, token, key), or inherent (biometric), with MFA raising assurance for sensitive actions. Protocols such as OIDC handle federated identity; sessions or tokens carry the authenticated context between requests. Assurance levels matter: a password-only session may browse, while changing payout details demands step-up authentication with a second factor.

Authorisation models range from ACLs per resource, through role-based (RBAC) and attribute-based (ABAC) policies, to relationship-based checks (owner, member, shared-with). Enforcement must be server-side, per request and per object, deny-by-default, and centralised enough to audit — scattered ad-hoc checks are where gaps breed. Policy engines (OPA, Cedar) separate policy from code for testability.

```
every request: authenticate(principal) → authorise(principal, action, resource)
IDOR test: can user A fetch /orders/{B's id}? must be 403/404
deny by default; explicit allow; log denials for detection
```

Service-to-service calls need both too: mTLS or signed tokens authenticate the calling service, and scopes or policies authorise its actions, with the end-user context propagated so downstream checks are not bypassed by a trusted intermediary. Audit logs record who did what to which resource, distinguishing authentication events from authorisation decisions for incident forensics.

## Worked example

Hypothetical: a health app authenticates users with strong MFA, then serves lab results at /results/{id} checking only that a valid session exists. An attacker with one legitimate account increments IDs and downloads thousands of strangers' reports — authentication worked perfectly, authorisation was absent. The fix checks per object that the result belongs to the requesting patient or a clinician with a care relationship, returns 404 for others to avoid confirming existence, and adds tests enumerating cross-user access for every endpoint. Rate limiting and anomaly alerts on ID-scanning patterns provide detection depth behind the fix.

Authorisation decisions also need freshness semantics: when a user is removed from a team or a sharing link is revoked, cached permissions and long-lived tokens can keep access alive beyond the revocation moment, so sensitive systems check current state or bound token lifetime tightly. Delegated and impersonation access — support staff viewing an account, admins acting on behalf — requires explicit scoping, time limits, and audit entries distinguishing the actor from the account owner. These edge cases, not the happy path, are where access-control audits and breaches concentrate.

Authentication strength and authorisation scope should also be reviewed together whenever roles, sharing features, or integration partners change, because new capabilities quietly widen what a single compromised account can reach across the whole product surface.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Authentication only (login wall) | Simple; stops anonymous access | Any account reaches any object by ID — classic IDOR breach |
| Per-object authorisation checks | Least privilege enforced where data lives | Must be applied everywhere; centralise or gaps appear |
| RBAC roles | Manageable coarse permissions; auditable | Role explosion; cannot express ownership or context alone |
| ABAC/policy engine | Context-aware: owner, time, device, risk | Policy complexity; needs testing and decision logging |

## Failure modes & traps

- Checking login state but not resource ownership, enabling IDOR enumeration of other users' data.
- Authorisation enforced only in the UI by hiding buttons, while the API happily serves direct requests.
- Trusting client-supplied user IDs or role claims without server-side verification against the session.
- Service-to-service calls dropping end-user context, so downstream authorisation sees only a trusted service.
- Fail-open defaults: new endpoints shipping without policy because deny-by-default was not the framework behaviour.
- Authorisation decisions unlogged, making breach scoping and forensics guesswork.

## Interview follow-ups

**Q1. Authentication vs authorisation in one line?** Authentication proves who you are; authorisation decides what you may do to a specific resource, checked per request server-side.

**Q2. What is IDOR and how is it prevented?** Insecure direct object reference: accessing others' objects by ID; prevent with per-object ownership/relationship checks and cross-user access tests.

**Q3. Where should checks live?** Server-side, deny-by-default, centralised policy where possible, applied at the data-access layer so new endpoints inherit protection.

**Q4. Why step-up authentication?** Sensitive actions deserve higher assurance than browsing; re-verify with MFA before payout changes, exports, or privilege grants.

## Deep dive — derivations, edge cases and decision rules

**Coverage arithmetic.** Authentication strength and authorisation coverage multiply, they do not substitute. Let $a$ be the probability an attacker obtains any valid low-privilege account (self-registration often makes $a \approx 1$), let $c$ be the fraction of object-access paths that enforce a per-object check, and let $N$ be the number of reachable objects. If unprotected paths expose objects uniformly, expected exposed objects are roughly:

$$E[\text{exposed}] \approx a \cdot (1-c) \cdot N$$

The derivation is deliberately brutal: with $N=2{,}000{,}000$ records and an apparently excellent $c=0.999$, about $2{,}000$ records remain reachable, because the missing 0.1% is usually one forgotten export, search, or bulk endpoint rather than a random slice. Coverage must therefore be measured over *paths* (REST, GraphQL fields, batch jobs, signed URLs, websocket subscriptions, admin impersonation), not over lines of policy code. Assurance composes similarly: if a session was authenticated at level $L_1$ (password) and an action needs $L_2$ (hardware-backed MFA), no amount of authorisation correctness repairs the gap, because the principal itself may be the attacker. Conversely step-up cannot fix a missing ownership check; the legitimate-but-curious user passes every factor. This is why the two checks answer different predicates — $\text{authN}: \text{principal} = p$ versus $\text{authZ}: (p, \text{action}, \text{object}, \text{context}) \in \text{allow}$ — and why conflating them in one boolean `isLoggedIn` destroys information the second predicate needs, such as authentication age, factor type, and delegation chain.

**Second example (hypothetical).** A hypothetical invoicing SaaS has 40,000 tenants, 3.2 million invoices, and 140 API routes. An audit finds per-object checks on 139 routes; the missing one is a PDF-export route accepting sequential invoice IDs. Here $1-c = 1/140 \approx 0.007$, yet the exposed set is not 0.7% of invoices — the export route can enumerate all 3.2 million, so $E[\text{exposed}]$ approaches $N$ for a patient attacker at, say, 20 requests/second, i.e. full enumeration in about 44 hours, or under 3 hours at 300 requests/second across distributed IPs. Sensitivity check: halving the rate limit to 10 requests/second only doubles enumeration time to roughly 89 hours; it does not change the outcome class. Doubling check coverage by fixing that single route, by contrast, collapses exposure to near zero. The lesson is that sensitivity to $c$ near 1 is discontinuous when one path is a bulk oracle, while sensitivity to throttling is merely linear — spend on the check, use throttling as detection.

**Edge cases beyond the usual list.** Time-of-check/time-of-use races let a user pass a check, lose membership mid-request, and still complete a long export started earlier; bind authorisation to the data snapshot or re-check at commit. Search indexes leak through counts and snippets even when document fetch is protected, so filters must be pushed into the query, not applied to the result page. Negative authorisation (explicit bans, legal holds) must override group-derived allows, or a removed-but-still-in-a-group user retains access. Confused-deputy flows arise when a background worker runs with service privileges on user-supplied IDs. Finally, error semantics matter: distinguishing 403 from 404 confirms existence, which is itself information for sensitive object types.

**Decision rules.** If an endpoint accepts an object identifier, then enforce ownership or relationship at the data-access layer, because route-level checks are forgotten exactly once. If the action moves money, exports bulk data, or changes credentials, then require step-up authentication *and* a fresh authorisation decision, because session age and cached roles are both stale evidence. If a check cannot be evaluated (policy service down, attribute missing), then deny for writes and sensitive reads, because fail-open converts an outage into a breach. If support or admin impersonation exists, then scope it, time-box it, and log actor-versus-owner separately, because otherwise forensics cannot attribute actions.

### Sources
- [OWASP Top 10: Broken Access Control](https://owasp.org/Top10/A01_2021-Broken_Access_Control/)
- [NIST SP 800-63B: Authentication and Lifecycle Management](https://pages.nist.gov/800-63-3/sp800-63b.html)

## Cheat sheet

- Authenticate who; authorise what, per request, per object, server-side.
- Deny by default; explicit allow; log denials.
- IDOR = login checked, ownership not; test cross-user access everywhere.
- Propagate end-user context through service calls.
- Step-up MFA for sensitive actions beyond session assurance.
