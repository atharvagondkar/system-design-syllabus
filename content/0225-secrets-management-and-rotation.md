---
title: Secrets management and rotation
group: 11 · Security & privacy
order: 225
---
# Secrets management and rotation

## Definition

Secrets management governs how credentials — API keys, database passwords, tokens, certificates, signing keys — are generated, stored, distributed to workloads, rotated, and revoked. Dedicated systems (HashiCorp Vault, cloud secret managers) replace secrets in code, config files, and environment sprawl with authenticated, audited, short-lived issuance: workloads prove identity and receive secrets with TTLs, ideally dynamic credentials created per consumer and expiring automatically. Rotation without downtime, through overlapping validity, turns a leaked secret from a permanent compromise into a bounded window.

## Intuition

A secret in a git repository is published, however private the repo feels; scanners find committed keys within minutes of a push to public hosts, and private repos leak through forks, laptops, and departed employees. The management goal is that secrets are never seen by humans, never stored where code lives, live briefly, and can be killed instantly. Every long-lived static credential shared across environments is a standing invitation with no expiry date.

## Diagram

```
[Workload identity] --> [Secrets manager] --> [Short-lived secret]
                              | rotate with overlap, audit every read
                              v
                        [Revoke instantly on leak]
```

## How it works / Formal theory

Workloads authenticate via platform identity — cloud IAM roles, Kubernetes service accounts, SPIFFE identities — and fetch secrets at startup or via sidecar/agent injection, over TLS, with every access audit-logged. Dynamic secrets go further: Vault-style database credentials generated per service instance with hour-scale TTLs, so revocation is expiry and attribution is exact. Static secrets that cannot be dynamic are rotated on schedule with dual-validity overlap: issue new, deploy consumers, revoke old, verify no usage of the old remains in logs.

```
secret lifecycle: generate → distribute (identity-bound) → rotate (overlap) → revoke → audit
dynamic credential TTL: minutes–hours; static rotation: days–weeks by sensitivity
blast radius rule: unique secret per service per environment; never shared
```

Environment separation is absolute: production secrets never exist in development, and developers never hold production credentials — break-glass access is exceptional, approved, logged, and time-boxed. Secret scanning in CI and pre-commit hooks catches accidental commits; if one lands, rotation is mandatory because deletion from history does not un-publish it. Caching secrets in workload memory balances secret-manager availability against freshness; the manager itself becomes critical infrastructure needing HA, since a secrets outage blocks deploys and restarts.

Certificates are secrets with public halves: automate issuance and rotation via ACME or internal PKI with short lifetimes, monitoring expiry as a paging alert long before failure.

## Worked example

Hypothetical: a company discovers a database password committed to a repository two years earlier, shared by three services in production. Remediation with a secret manager: each service gets its own dynamic credential with 1-hour TTL issued against its workload identity, the shared password is revoked, and audit logs now attribute every database login to a service instance. A later laptop theft yields no production credentials because none were ever on it. Contrast the pre-manager state where rotating that one password meant coordinated downtime across three teams, so it simply never happened — rotation friction is why secrets age, and removing friction is the manager's real product.

Secret sprawl audits should hunt beyond repositories: CI variables, container images, Terraform state, chat messages, tickets, and laptop dotfiles all accumulate credentials that inventory must find and rotation must kill. Short-lived cloud credentials via OIDC federation from CI systems eliminate stored cloud keys entirely and exemplify the direction: identity assertions instead of possessed secrets. Break-glass procedures for secret-manager outage — sealed emergency credentials, dual control, mandatory post-use rotation — prevent the manager's own failure from becoming a company-wide lockout.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Vault / cloud secret manager | Identity-bound issuance, dynamic secrets, audit, rotation | Critical infrastructure to run HA; integration effort per workload |
| Environment variables from CI | Simple, no new service | Secrets sprawl across CI, hosts, logs; rotation is manual redeploy |
| Secrets in code/config repos | Zero setup | Published on leak; history never forgets; no revocation story |
| Dynamic short-lived credentials | Expiry as revocation; exact attribution; minimal window | Requires issuer integration with each target system |

## Failure modes & traps

- Secrets committed to git, then 'fixed' by deleting the line while the value remains in history and forks.
- One shared credential across services and environments, making rotation a coordinated outage nobody schedules.
- Developers holding production secrets on laptops for debugging convenience.
- Rotation without overlap, causing downtime that teaches teams never to rotate again.
- Secret manager as single point of failure with no caching or HA, blocking restarts during its outage.
- No scanning or audit, so leaked or misused secrets are discovered by attackers first.

## Interview follow-ups

**Q1. Why dynamic secrets over stored static ones?** Per-consumer, short-lived credentials make expiry the revocation mechanism and give exact attribution; a leak's window shrinks to the TTL.

**Q2. A secret was committed to git — now what?** Rotate/revoke it immediately; history rewriting does not un-publish. Then add scanning to prevent recurrence.

**Q3. How does rotation avoid downtime?** Dual-validity overlap: issue new, roll consumers, verify old unused in logs, then revoke old.

**Q4. Who should hold production secrets?** Workloads via platform identity, not humans; break-glass access is approved, logged, and time-boxed.

## Deep dive — derivations, edge cases and decision rules

**Exposure windows and lease load.** Model secret leakage as a Poisson process with rate $\lambda$ per secret per year — through logs, laptops, repos, chat. A static secret rotated every $T$ years has expected exposure, given a leak at a uniform time in the cycle, of $T/2$, and the probability it leaks at all before rotation is $1 - e^{-\lambda T}$. Shortening $T$ therefore buys linear exposure reduction but, past a point, operational churn dominates; dynamic credentials change the shape entirely by making $T$ minutes-to-hours and scoping each credential to one consumer, so expected blast radius becomes $\text{TTL} \times \text{one consumer's privileges}$ instead of $\text{years} \times \text{everyone sharing it}$:

$$P(\text{leak before rotation}) = 1 - e^{-\lambda T}, \qquad E[\text{exposure}] \approx \frac{T}{2}$$

The cost side is lease traffic: $N$ workload instances renewing every $\tau$ seconds generate $N/\tau$ requests/second against the secrets manager, plus database user creation churn for dynamic credentials. With $N = 20{,}000$ instances and $\tau = 3{,}600$ s, that is about 5.6 renewals/second — trivial — but if an outage synchronises renewal timers, the same fleet can thundering-herd at restart, so jittered renewal at a random fraction of TTL is standard. Overlap rotation has its own window arithmetic: dual validity must exceed the slowest consumer's deploy or cache-refresh lag, or rotation itself causes the outage that teaches teams to stop rotating.

**Second example (hypothetical).** A hypothetical e-commerce platform runs 350 services across 3 environments. Initially each environment shares one database password: 3 secrets, each with full privileges, unrotated for 2 years. Moving to per-service dynamic credentials with 1-hour TTL creates $350 \times 3 = 1{,}050$ distinct credential streams; at an average of 6 instances per service, renewals are about $6{,}300/3{,}600 \approx 1.75$ per second. A leaked credential now exposes one service's least-privilege database role for at most an hour, versus everything indefinitely. Sensitivity check: doubling TTL to 2 hours halves renewal traffic — saving under one request/second — while doubling maximum exposure; clearly a bad trade at this scale. Halving TTL to 30 minutes doubles renewals to 3.5/second and halves exposure, still cheap. The sensitivity flips only when instance counts reach hundreds of thousands or the target system penalises user creation, at which point longer TTLs with jitter earn their keep.

**Edge cases beyond the usual list.** Secrets leak through crash dumps, core files, heap snapshots, and error-reporting payloads that capture environment variables. CI caches and build artefacts bake in credentials fetched during the build. Terraform and other infrastructure state files store generated passwords in plaintext unless explicitly protected. Connection pools keep using revoked credentials until connections recycle, so revocation must drain pools, not just delete the secret. Sealed emergency credentials for secrets-manager outage are themselves secrets needing dual control and post-use rotation. Deleting a secret from the manager does not revoke copies already distributed; only target-side invalidation does, which is why dynamic credentials tied to real database users beat stored strings. Audit logs of secret reads become a map of your infrastructure and need protection too.

**Decision rules.** If a credential can be issued dynamically per consumer, then do that, because expiry-as-revocation removes the rotation-coordination problem. If a secret must be static, then scope it to one service and environment and rotate with overlap longer than the slowest consumer's refresh lag, because shared secrets make rotation a multi-team outage. If a secret appears in git history, chat, or a ticket, then rotate first and investigate second, because deletion does not un-publish. If the secrets manager is on the startup path, then cache with jittered renewal and run it HA, because its outage must not become a fleet-wide restart failure.

### Sources
- [HashiCorp Vault: static and dynamic secrets](https://docs.hashicorp.com/vault/tutorials/get-started/understand-static-dynamic-secrets)
- [AWS Secrets Manager: rotating secrets](https://docs.aws.amazon.com/secretsmanager/latest/userguide/rotating-secrets.html)

## Cheat sheet

- Secrets issued to workload identity, audited, short-lived; never in git.
- Dynamic credentials: TTL minutes–hours, expiry is revocation.
- Unique secret per service per environment; rotate with overlap.
- Scanning in CI/pre-commit; committed secret = rotate immediately.
- Secret manager is critical infra: HA plus client-side caching.
