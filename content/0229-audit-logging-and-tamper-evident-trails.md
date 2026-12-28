---
title: Audit logging and tamper-evident trails
group: 11 · Security & privacy
order: 229
---
# Audit logging and tamper-evident trails

## Definition
An audit log is a durable, append-only record of security-relevant actions: who (authenticated principal, service identity, or API key), did what (verb and resource), when (trusted timestamp), from where (IP, device, session), with what result, and ideally the before/after state or a reference to it. It differs from debug/application logs, which are high-volume, sampled, and disposable. A tamper-evident trail adds cryptographic evidence that records were not altered, deleted, or reordered after the fact, without necessarily making alteration impossible. WORM (write once, read many) storage, object-lock retention, and separate administrative domains make alteration hard; hashing makes it detectable.

## Intuition
Think of a bank ledger crossed with a sealed evidence bag. Ordinary logs answer 'why did the request fail?'; audit logs answer 'who exported the customer table at 02:13, and can we prove nobody edited that answer later?' The adversary in scope includes a malicious insider or a compromised application credential, so the writer of an event must not also hold delete rights over its history. Separation of duties is the core intuition: the application may append, auditors may read, and nobody in the normal path may rewrite.

## Diagram

```
[Events] --> [Append-only log: hash-chained] --> [Anchor: KMS signature]
                  tamper-evident: alter/delete/reorder breaks chain
```

## How it works / Formal theory
Emit events at the authorisation decision point, not only in the UI, and capture denied attempts as well as successes. A useful schema is fixed and versioned: `event_id, ts, actor_id, actor_type, tenant_id, action, resource_type, resource_id, outcome, source_ip, session_id, request_id, before_hash, after_hash, reason`. Avoid storing secrets, full payloads, or unnecessary PII; store hashes or field-level diffs of sensitive values.

Tamper evidence usually uses a hash chain per stream (per tenant or per shard, to avoid a global serialisation point):

```
H_0 = SHA256(genesis || stream_id)
H_n = SHA256(H_{n-1} || canonical(event_n) || n)
```

Canonical serialisation matters: field order, Unicode normalisation, and number formatting must be deterministic or verification produces false alarms. Periodically anchor the chain head outside the system — sign it with a KMS/HSM key, publish it to a separate account, or use a transparency-log style Merkle tree. With a Merkle tree over a batch of `N` events, an inclusion proof is `O(log N)` hashes: for 1,048,576 events, 20 hashes (640 bytes with SHA-256) prove one event belongs to the anchored root. Verification recomputes hashes and checks sequence numbers for gaps.

Delivery must be reliable but must not silently lose events when the audit sink is down. The transactional outbox pattern writes the business change and audit event in one database transaction, then a relay publishes to append-only storage (for example S3 Object Lock in compliance mode, Azure immutable blob storage, or GCS retention-locked buckets). Decide explicitly between fail-closed (block a privileged action if it cannot be audited) and fail-open with local spooling and alerting; for privilege grants, exports, and deletions, fail-closed is usually correct. Retention is set by regulation and investigation needs — commonly 1–7 years — with legal hold overriding expiry. Clock discipline matters: record both event time and ingest time, synchronise with NTP, and treat timestamps as approximate unless a trusted timestamping authority is used.

## Worked example
Hypothetical: a SaaS admin console handles 40 million auditable actions per day. At 700 bytes per canonical event that is 28 GB/day raw, about 10 TB/year before compression; JSON with repeated keys typically compresses 5–10x in columnar/Parquet form, so budget roughly 1–2 TB/year retained. Partition chains by tenant hash into 256 streams: average 156,000 events/stream/day, so no single chain head is a throughput bottleneck, while a hot tenant still gets ordered records within its stream. Anchor each stream head every 5 minutes with a KMS signature: 256 × 288 = 73,728 signatures/day, trivial cost, and the maximum undetectable rewrite window is bounded by the anchoring interval plus detection lag. If an attacker deletes 1,000 events, sequence gaps and the next anchored head mismatch expose it even if they recompute the local chain.

## Comparisons & trade-offs
| Approach | Detects edit/delete | Prevents edit/delete | Cost / complexity | Weakness |
|---|---|---|---|---|
| Plain DB table + app logs | No | Only via permissions | Lowest | DBA/app credential can rewrite history |
| Append-only WORM/object lock | Indirectly | Yes, until retention expiry | Low–medium | Does not prove completeness before ingest |
| Hash chain | Yes, incl. reorder | No | Medium; canonicalisation care | Attacker can recompute whole chain if no external anchor |
| Hash chain + signed anchors | Yes | Practically, for anchored prefix | Medium | Unanchored tail window remains |
| Merkle transparency log | Yes, with inclusion proofs | No | Higher | Operational and proof-serving complexity |

## Failure modes & traps
- **Auditing only successes:** denied privilege-escalation attempts are often the earliest intrusion signal.
- **Mutable 'audit' table in the app database** with the same credentials as the application — one SQL injection erases evidence.
- **Logging secrets or full request bodies**, turning the audit store into the highest-value breach target; hash sensitive fields instead.
- **Non-canonical hashing** (dict ordering, floats) causing verification to fail on legitimate records and teams to disable it.
- **A single global hash chain** serialising all writes; shard by tenant/stream and anchor each head.
- **Fail-open by default** so an attacker first breaks the audit pipeline, then acts unrecorded; alert on audit-ingest lag and gaps.
- **No read auditing:** who viewed/exported sensitive data matters as much as who changed it.

## Interview follow-ups
**Q: Hash chain or WORM storage — which do you pick?** A: Both, for different jobs. WORM/object-lock prevents deletion within retention; the hash chain with externally signed anchors detects edits, reordering, and gaps, including by someone who bypasses storage controls. Either alone leaves a hole.

**Q: How do you avoid audit logging slowing every request?** A: Write the event in the same local transaction via an outbox (one extra indexed insert), relay asynchronously, and keep events small and schema-fixed. Only the highest-risk actions synchronously wait for durable append.

**Q: An attacker compromises the app server. What survives?** A: Events already relayed to a separate account with object-lock and anchored heads cannot be rewritten undetectably. The exposure is the unrelayed tail, so minimise relay lag, alert on it, and fail closed for privileged actions.

**Q: How do you prove a specific event existed at a given time?** A: Show the event, its position in the chain or Merkle inclusion proof, and the signed anchor covering it with its timestamp. That proves existence no later than the anchor time, subject to clock trust.

**Q: What do you do when verification fails?** A: Treat it as a security incident: freeze retention/deletion, preserve the suspect segment and anchors, identify the first divergent sequence number, and scope which actions after that point cannot be trusted.

## Deep dive — derivations, edge cases and decision rules

**Derivation: anchoring interval bounds the rewrite window.** Let a stream accept events at rate $\lambda$ events/s and anchor its head every $T$ seconds. An attacker who can rewrite unanchored storage can undetectably replace at most the events since the last externally signed anchor, because any change to an anchored prefix changes $H_n$ and fails against the signed head. The expected exposed tail, assuming compromise uniformly within an interval, is half the interval's events:

$$E[\text{exposed}] = \frac{\lambda T}{2}, \qquad \text{worst case} = \lambda T$$

Verification cost is the other side of the trade. Recomputing a chain segment of $N$ events costs $N$ hashes; with Merkle batching, proving one event costs $\lceil \log_2 N \rceil$ hashes, so batch size trades proof size against anchor frequency. Hashing throughput is rarely binding: SHA-256 at even a conservative 200 MB/s per core over 700-byte events sustains roughly 285,000 events/s/core, far above typical per-stream rates once sharded. The binding constraints are instead fsync/append latency on the outbox relay and KMS signing quotas if $T$ is made very small across many streams. Total signatures per day scale as streams $\times 86400/T$, so halving $T$ doubles signing calls while only halving expected exposure — diminishing returns once $T$ is below your detection-and-response time.

**Second hypothetical example.** Hypothetical: a fintech ledger audit stream (separate from the SaaS example above) records 3 million privileged actions/day across 32 streams, about 1.09 events/s/stream average but 40 events/s/stream at peak. Anchoring every 60 s gives worst-case exposed tail $40 \times 60 = 2{,}400$ events/stream at peak, expected 1,200. Signatures: $32 \times 1{,}440 = 46{,}080$/day. Sensitivity: if peak rate doubles to 80 events/s, worst-case exposure doubles to 4,800 events while signature count is unchanged — exposure scales with $\lambda$, not with signing cost. If instead $T$ halves to 30 s, exposure halves to 1,200 worst case but signatures double to 92,160/day. If event size doubles to 1.4 KB, storage doubles but neither exposure nor proof size changes, because hashes are fixed-size. So tune $T$ for exposure, shard count for throughput, and retention/compression for storage independently.

**Edge cases beyond the basics.** (1) *Forked chains after failover:* two relays appending to the same stream during a partition create divergent heads; sequence allocation must be single-writer per stream or forks must be detectable and reconcilable, never silently merged. (2) *Clock rollback:* an NTP correction moving event time backwards breaks naive time-ordered queries; order by sequence number, treat timestamps as metadata. (3) *Schema evolution:* adding a field changes canonical bytes; version the canonicalisation and verify old segments under their original version forever. (4) *Crypto-shredding conflict:* GDPR/DPDP erasure of a subject inside an immutable chain requires per-subject encryption keys destroyed on erasure, or storing only hashes of personal fields, otherwise immutability and erasure collide. (5) *Anchor key compromise:* a stolen signing key lets an attacker anchor a forged chain going forward; keep keys in HSM/KMS with separate admin domain and publish anchors to a second account so history before compromise stays verifiable. (6) *Backpressure amnesia:* spool files filling during a sink outage silently drop oldest events unless spool-full is fail-closed and alarmed.

**Decision rules.** If an action grants privilege, exports data, or deletes records, then fail closed when audit append is unavailable, because an unaudited privileged action is worse than a delayed one. If actions are high-volume reads, then fail open with local spooling plus lag alerts, because blocking reads creates a denial-of-service lever. If one tenant exceeds roughly a third of a stream's throughput, then give it a dedicated stream, because its burst otherwise defines everyone else's anchor exposure. If regulators or customers must verify without trusting you, then use Merkle transparency-style proofs with externally published roots, because a private hash chain only convinces parties who trust your anchor store. If retention exceeds the lifetime of your hash algorithm's safety margin, then plan re-anchoring with a stronger hash before the old one weakens, because verification must outlive the cryptography.

### Sources
- [RFC 6962: Certificate Transparency](https://www.rfc-editor.org/rfc/rfc6962)
- [Amazon S3 Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html)

## Cheat sheet
- Schema: actor, action, resource, outcome, time, source, request/session ID, before/after hash — no secrets.
- `H_n = SHA256(H_{n-1} || canonical(event_n) || n)`; shard chains by tenant, anchor heads with KMS signatures.
- Merkle inclusion proof = `log2(N)` hashes; 1M events → 20 hashes.
- Outbox for atomicity; separate account + object lock/WORM; fail closed for privileged actions.
- Audit denials and reads/exports, not just successful writes; alert on ingest lag and sequence gaps.
