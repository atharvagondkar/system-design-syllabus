---
title: Data retention, deletion and GDPR erasure in storage
group: 8 · Storage & files
order: 177
---
# Data retention, deletion and GDPR erasure in storage

## Definition
Retention policy defines how long each data category is kept and when it is deleted or anonymised; GDPR erasure (Article 17, right to be forgotten) requires deleting a person's personal data on request, subject to legal exceptions, across production systems, replicas, backups, caches, logs, and derived datasets within a reasonable period (one month, extendable). Storage design must make deletion findable, executable, and provable.

## Intuition
Systems are built to remember; deletion asks them to forget selectively, everywhere, including places copies leaked to: search indexes, analytics tables, event logs, backups, ML training sets. If you cannot enumerate where a user's data lives, you cannot erase it. Retention limits are the preventive version: data deleted on schedule cannot leak, breach, or require erasure later.

## Diagram

```
[Erasure request] --> [Erasure service] --> [DB] [Search] [Warehouse]
                             |              [Events] [Backups: crypto-shred]
                             +--> [Ack tracking + audit record]
```

## How it works / Formal theory
Foundations: a data inventory mapping categories to systems and lawful basis; retention schedules per category (e.g. logs 90 days, invoices 7 years for tax, inactive accounts deleted after 2 years); automated lifecycle expiry (S3 lifecycle, TTLs in databases, partition dropping in warehouses). Erasure execution typically: verify identity and exceptions (legal hold, financial records), delete/anonymise in primary stores, propagate via deletion events (tombstones) to indexes, caches, warehouses, and processors, and handle backups by expiry (backups age out within a defined window; erasure applies on any restore) or crypto-shredding. Crypto-shredding encrypts each subject's data with a per-subject key; destroying the key renders all copies — including backups and event logs — unrecoverable, solving immutable-store erasure. Pseudonymisation (replacing identifiers with tokens) reduces exposure but is not erasure if re-identification is possible. Deletion must also cover derived data: aggregates that can single out a person, embeddings, and training data where feasible.

```
erasure SLA: request -> verified -> primary deletion -> propagation -> confirmation
backup handling: expire within N days OR crypto-shred keys immediately
evidence: deletion log (who/when/what systems) without retaining the erased data itself
```

## Worked example
Hypothetical: a consumer app receives 2,000 erasure requests/month. User data lives in Postgres (profile, orders), object storage (photos), Elasticsearch (profile index), a warehouse (events partitioned by day), Kafka topics (30-day retention), and backups (35-day PITR). Manual handling at 2 hours each is 4,000 hours/month — impossible; automation is mandatory. Design: an erasure service emits a `UserErasureRequested` event; each system owner implements a handler deleting by user_id and acknowledging; the service tracks acknowledgements and escalates after 7 days. Warehouse deletion uses partition-level rewrite or Iceberg/Delta row deletes for affected partitions. Kafka events age out in 30 days; photos are crypto-shredded per user so backups become unreadable immediately. Orders retained for tax law are anonymised (name/address removed, amounts kept) under the legal-obligation exception, documented in the response.

Data minimisation upstream reduces erasure burden downstream: collect only fields with a purpose, avoid putting personal data in event payloads and logs where IDs suffice, and separate identity data from behavioural data so deletion touches a small, well-defined store. Every free-text field and every copied extract is future erasure work; design reviews should ask where a new field will need to be deleted from.

Processors and subprocessors extend the boundary: analytics vendors, support tools, and email providers holding personal data must receive and honour deletion instructions contractually and technically. The erasure orchestrator should treat external processors as handlers with acknowledgements, not as an afterthought handled by email.

## Comparisons & trade-offs

| Technique | Covers backups/logs | Speed | Complexity | Notes |
|---|---|---|---|---|
| Hard delete + propagation events | No, expiry-based | Fast in primaries | Medium | Standard approach |
| Crypto-shredding | Yes, instantly | Key deletion | Key management per subject | Best for immutable stores |
| Anonymisation | Partially | Fast | Re-identification risk | For legally retained records |
| Backup expiry only | Eventually | Slow (window) | Low | Must document and honour on restore |
| Tombstone + lazy purge | Eventual | Fast visibility | Medium | Data lingers until compaction |

## Failure modes & traps
- Deleting the profile row while photos, indexes, warehouse rows, and exports retain everything.
- Backups restored after erasure resurrecting deleted users because restore runbooks skip re-applying deletions.
- Logs and analytics events containing emails/names in free-text fields nobody inventoried.
- Erasure handlers that fail silently; no acknowledgement tracking or escalation.
- Retaining data "just in case" without lawful basis or schedule, inflating breach exposure.
- Deleting data under legal hold or tax retention, creating the opposite compliance failure.

## Interview follow-ups
**Q1: How do you erase a user from an immutable event log?** Crypto-shredding with per-subject keys, or tombstone plus compaction/rewrite; document backup expiry. Plain deletion contradicts immutability.
**Q2: Design erasure across 20 microservices.** Central erasure orchestrator, per-service handlers consuming deletion events, acknowledgement tracking, retries, escalation, and an audit record.
**Q3: Retention vs analytics value conflict?** Aggregate/anonymise after the retention window so trends survive without personal data; justify any longer retention with a lawful basis.
**Q4: What do you do about backups?** Define a backup expiry window, apply deletions on restore, or crypto-shred; state the approach in the privacy notice.

## Deep dive — derivations, edge cases and decision rules

Erasure completeness can be modelled as a coverage problem. If personal data for one subject lives in $n$ systems and each system's handler succeeds independently with probability $p$, the probability of complete erasure is $p^n$; with $n = 20$ systems and $p = 0.98$ per handler, completeness is only $0.67$, so a third of requests silently leave residue somewhere. That arithmetic is why acknowledgement tracking and retries are not bureaucracy: raising per-handler success to $0.999$ through retry-until-ack lifts completeness to $0.98$, and the residual is then dominated by systems missing from the inventory entirely — the unknown $n$. Crypto-shredding changes the structure: if every copy is encrypted under a per-subject key $K_u$ wrapped by a master key, destroying $K_u$ erases all copies in one operation, including backups and immutable logs, with completeness depending on a single key-management action. The cost is key count: one wrapped key per subject means millions of small key records, and decryption on every read path must fetch and unwrap $K_u$, adding latency and a hard dependency on the key service's availability. A middle design encrypts per subject only the fields that are personal data, leaving behavioural facts readable for analytics after erasure.

$$P(\text{complete}) = \prod_{i=1}^{n} p_i \qquad \text{vs.} \qquad P(\text{shredded}) = P(K_u \text{ destroyed}) \cdot P(\text{no plaintext copies})$$

The second factor is the catch: crypto-shredding only works if plaintext never leaked into logs, search indexes, or exports, so it must be designed in from the first write, not retrofitted.

Hypothetical second example: a health-adjacent fitness app with 8 million users receives 600 erasure requests a month. Data lives in 14 systems. The team measures handler success at 97% per system per attempt, mostly failing on a warehouse merge job and a support-tool export. Completeness per request is $0.97^{14} \approx 0.65$. Adding acknowledgement tracking with automatic retry for 14 days lifts effective per-system success to 99.9%, giving completeness near 0.986, and the remaining failures are escalated to a human queue averaging 8 cases a month. Sensitivity: adding a new analytics vendor as a fifteenth system without registering its handler drops completeness back down not through $p$ but through inventory — that system's $p$ is effectively zero, making the product zero. The control that matters most is therefore a launch checklist gate: no new store of personal data ships without an erasure handler and inventory entry, verified in code review.

Edge cases are legal as much as technical. Erasure rights yield to legal obligations — tax records, fraud-prevention logs, and litigation holds — so the correct action is often partial: anonymise the identity fields, retain the transaction amounts, and document the basis. Aggregates are safe only if they cannot single out a person; a cohort of three users with a rare attribute is still personal data. Machine-learning models trained on erased data sit in a grey zone: regulators have generally accepted that retraining on every erasure is disproportionate, but memorisation-prone models and per-user embeddings should be deleted, and training-set exclusion lists must prevent re-ingestion. Backups restored for disaster recovery must re-apply the erasure log before serving traffic, which means the erasure log itself — a list of erased subject IDs — must be retained and protected, a deliberate, minimal exception to forgetting.

Decision rules: respond within one month, with handler acknowledgements due in 7 days and escalation at 14. Treat any system without an automated handler as a launch blocker once erasure volume exceeds about 50 requests a month. Adopt per-subject crypto-shredding when immutable stores (event logs, WORM backups) hold personal data and cannot be rewritten. Set retention defaults per category — for example raw logs 90 days, inactive accounts 24 months — and review them annually. Audit by sampling erased IDs quarterly and searching every inventoried system; a single hit is a process defect, not bad luck.

### Sources
- [GDPR Article 17, right to erasure](https://gdpr-info.eu/art-17-gdpr/)
- [ICO guidance on the right to erasure](https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/individual-rights/individual-rights/right-to-erasure/)## Cheat sheet
- Inventory first: you cannot erase what you cannot find.
- Retention schedules + automated expiry prevent accumulation.
- Erasure = primary delete + propagation events + acknowledgements + audit.
- Crypto-shredding solves backups/event logs: destroy the per-subject key.
- Legal exceptions (tax, legal hold) mean anonymise/retain narrowly, documented.
- Restore runbooks must re-apply deletions.
