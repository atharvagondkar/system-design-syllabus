---
title: Password storage: hashing, salting, breach response
group: 11 · Security & privacy
order: 222
---
# Password storage: hashing, salting, breach response

## Definition

Password storage must assume the credential database will eventually leak and make offline cracking as expensive as possible: passwords are hashed with a slow, memory-hard, salted function — Argon2id preferred, bcrypt or scrypt acceptable — never encrypted reversibly and never hashed with fast functions like SHA-256. Salts are unique per password, defeating rainbow tables and cross-user precomputation. Breach response then combines forced resets, session revocation, user notification, and monitoring for credential stuffing, because leaked passwords are tried against every other service where users reused them.

## Intuition

Storing passwords is storing the keys to your users' other accounts, since reuse is rampant. The design goal is that a stolen database is a pile of expensive puzzles: each guess costs the attacker serious time and memory, each password must be attacked individually, and by the time any fall, resets have rendered them useless. Fast hashes fail this completely — a GPU tries billions of SHA-256 guesses per second — which is why deliberate slowness is the feature.

## Diagram

```
[Password] --> [Argon2id: salt + slow hash] --> [Stored: params+salt+hash]
[Login] -----> [Recompute + compare]     never plaintext / fast hash
```

## How it works / Formal theory

Argon2id with parameters tuned to roughly 250–500 ms and tens of MB of memory per verification (OWASP suggests at least 19 MiB memory, 2 iterations, parallelism 1 as a floor) balances login latency against cracking cost; bcrypt at cost 12+ is the legacy alternative, capped at 72-byte inputs. Salts of 16+ random bytes per password are stored alongside the hash with algorithm and parameters encoded, enabling parameter upgrades at next login via rehashing. A server-side pepper — a secret in an HSM/KMS mixed into hashing — adds defence if only the database leaks.

```
store: algorithm + params + salt + hash   (never plaintext, never reversible)
verify cost target ~250–500 ms; tune params to hardware, upgrade on login
online defence: rate limiting, breached-password screening, MFA
```

Online attacks complement offline ones: credential stuffing with billions of leaked pairs, password spraying against many accounts, and brute force. Defences include per-account and per-IP rate limiting with progressive delays, screening new passwords against known-breach corpora (k-anonymity APIs such as Have I Been Pwned), MFA/passkeys reducing password centrality, and anomaly detection on login patterns. Passkeys (WebAuthn) eliminate shared secrets entirely and are the strategic direction where client support allows.

Breach response is rehearsed, not improvised: confirm scope, force password resets for affected accounts, revoke sessions and tokens, notify users with clear guidance (especially about reuse elsewhere), preserve forensic evidence, and meet regulatory notification duties. Communication speed and honesty determine reputational damage more than the breach itself.

## Worked example

Hypothetical: a retailer's user database leaks with SHA-256 unsalted password hashes. Attackers crack the majority within days — common passwords in minutes — and credential-stuffing waves hit the retailer and unrelated services. Contrast Argon2id at 300 ms and 64 MiB per guess: a single GPU rig manages perhaps hundreds of guesses per second instead of billions, so cracking even a modest password space becomes economically absurd, and only the weakest passwords fall before forced resets complete. The hashing choice, made years earlier in an afternoon, decides whether a leak is an embarrassment or a catastrophe.

Password policy should follow modern guidance: length over composition rules, screening against breached corpora, no forced periodic rotation absent compromise, and generous maximum lengths so passphrases and password managers work. Login UX is security infrastructure — managers and passkeys succeed when flows support them, and fail when sites block pasting or impose arbitrary character bans. Hash-parameter upgrades, pepper rotation, and algorithm migration paths should be rehearsed before an incident forces them under pressure with the whole user base watching.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Argon2id (tuned) | Memory-hard, modern, OWASP-preferred; resists GPU/ASIC cracking | Parameter tuning needed; memory cost per login to capacity-plan |
| bcrypt cost 12+ | Battle-tested, widely available | 72-byte input cap; less memory-hard than Argon2 |
| Fast hash (SHA-256/MD5) | Trivial to implement | Billions of guesses/second offline; indefensible for passwords |
| Passkeys/WebAuthn | No shared secret to leak; phishing-resistant | Client/platform support variance; recovery flows need design |

## Failure modes & traps

- Encrypting passwords reversibly, so one key compromise exposes every credential in plaintext.
- Unsalted or globally salted hashes enabling rainbow tables and batch cracking across users.
- Hash parameters set once and never upgraded as hardware improves, silently weakening over years.
- No breached-password screening, letting users choose passwords already in every stuffing list.
- Breach response that resets passwords but leaves sessions and refresh tokens valid.
- Login rate limiting per IP only, defeated by distributed credential stuffing across botnets.

## Interview follow-ups

**Q1. Why slow hashing on purpose?** To make offline guessing expensive per attempt; verification cost of ~300 ms is invisible at login and ruinous at cracking scale.

**Q2. What does the salt actually prevent?** Precomputation and cross-user batch attacks; each password must be cracked individually even if two users chose the same one.

**Q3. What is a pepper?** A server-side secret from HSM/KMS mixed into hashing, so a database-only leak is insufficient to begin cracking.

**Q4. First moves after a credential breach?** Confirm scope, force resets, revoke sessions/tokens, notify users about reuse risk, preserve evidence, meet regulatory duties.

## Cheat sheet

- Argon2id tuned ~250–500 ms, unique salt per password, params stored with hash.
- Never plaintext, reversible encryption, or fast hashes for passwords.
- Rehash on login to upgrade parameters over time; consider KMS pepper.
- Online: rate limits, breached-password screening, MFA/passkeys.
- Breach: reset + revoke sessions + notify + forensics, rehearsed in advance.
