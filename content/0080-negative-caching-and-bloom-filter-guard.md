---
title: Negative caching and bloom-filter guard
group: 4 · Caching
order: 80
---
# Negative caching and bloom-filter guard

> 4.2 Cache failure modes & Redis · Priority P2
## Definition

Negative caching means caching the absence of data: when a lookup finds nothing — no such user, product, or row — you store a sentinel "not found" entry with a short TTL so repeated lookups for the same missing key stop at the cache instead of hitting the database every time. A bloom-filter guard is the complementary defence: a compact probabilistic set of all keys that do exist, checked before the database, so requests for keys that definitely do not exist are rejected without a database query. Both exist to stop cache penetration — traffic for non-existent keys bypassing the cache entirely and landing on the database.

## Intuition

A normal cache only helps for things that exist. An attacker, a buggy client retrying a deleted ID, or a crawler walking sequential IDs can generate unlimited distinct missing keys, each one a guaranteed cache miss and a database query. It is like a bouncer with a guest list: negative caching remembers "this specific person was already turned away", while a bloom filter is the bouncer glancing at a compact summary of the guest list and saying "definitely not on it" for most strangers, occasionally waving through someone who then gets checked properly at the door.

## Diagram

```text
Request key --> Cache hit? --yes--> return
                  | no
                  v
             Bloom filter: definitely absent --> return not-found
                           maybe present -----> DB query
Negative cache entry (short TTL) absorbs repeat probes for absent keys.
```

## How it works

**Negative caching mechanics.** On a database miss, write a sentinel value (e.g. empty string or a typed NULL marker) under the key with a shorter TTL than positive entries — commonly 30–300 seconds. The short TTL bounds the damage when the entity is created moments later: until expiry, reads wrongly report absence. Mitigate by explicitly deleting/overwriting the negative entry on creation, which most write paths can do since they know the key. Distinguish "not found" from "error": never negative-cache timeouts or 5xx responses, or a transient outage becomes a self-inflicted denial of service for its TTL.

**Bloom filter mechanics.** A bloom filter is a bit array of m bits with k hash functions. Adding a key sets k bits; checking a key tests those k bits. If any is 0, the key was definitely never added. If all are 1, the key is probably present, with false-positive probability:

```
p ≈ (1 - e^(-k*n/m))^k        n = inserted keys, m = bits
optimal k = (m/n) * ln 2
~10 bits per key -> p ≈ 0.8% at optimal k (≈7)
~16 bits per key -> p ≈ 0.05%
```

So 100 million existing keys need about 125 MB at 10 bits/key — small enough to hold in memory per service or in Redis Bloom (`BF.ADD`/`BF.EXISTS`; availability depends on Redis version/edition). False positives merely cost one database query that returns nothing (then negative-cache it); false negatives never happen for keys that were inserted — which is why the filter must be built from a complete snapshot and updated on every creation, or a real key gets wrongly rejected.

**Keeping the guard current.** Build the filter from a database scan, then maintain it via the write path or change-data-capture stream. Deletions are the awkward part: plain bloom filters cannot delete, so deleted keys linger as false positives (harmless, one wasted query) until a periodic rebuild; counting bloom filters or quotient/cuckoo filters support deletion at extra memory cost. Rebuild strategy: construct a fresh filter beside the live one, replay recent writes into it, then swap atomically.

**Layering.** Typical request path: local/Redis cache (positive and negative entries) → bloom check → database → populate cache (positive or negative). The bloom layer specifically absorbs high-cardinality random-ID probing that negative caching cannot, because each probed key is new and has no negative entry yet.

## Worked example (hypothetical)

Hypothetical: a URL-shortener resolves 30,000 redirects/sec; legitimate codes hit cache at 98%. A scraper starts probing random 6-character codes at 20,000/sec, essentially all non-existent. Without protection, the database absorbs 20,000 pointless point queries/sec and legitimate latency degrades. Add a bloom filter over 500 million existing codes: at 10 bits/code that is ~625 MB — large but feasible sharded in Redis, or accept ~0.8% false positives. Now ~99.2% of probes die at the filter; about 160/sec slip through as false positives, get negative-cached for 60s, and the database sees negligible extra load. Note the honest trade-off: the filter itself becomes infrastructure to build, replicate, and keep in sync with code creation — worth it only because penetration traffic is real.

## Comparisons & trade-offs

| Defence | Stops | Weakness |
|---|---|---|
| Negative caching | Repeated lookups of same missing key | Useless vs random distinct keys; stale-absence window |
| Bloom filter | Random non-existent keys at scale | False positives; sync/rebuild burden; no deletions |
| Rate limiting | Volume from abusive clients | Does not distinguish legit misses |
| Signed/unguessable IDs | Enumeration probing | Does not help buggy-client misses |
| DB index + cheap miss | Makes penetration survivable | Still consumes connections/CPU |

## Failure modes & traps

- **Negative-caching errors:** caching a timeout as "not found" converts a blip into minutes of false 404s.
- **Long negative TTL:** a newly created resource stays invisible; keep TTL short and invalidate on create.
- **Bloom filter not updated on writes:** new keys get rejected as definitely-absent — the one unforgivable bloom bug, since the design promises no false negatives.
- **Undersized filter:** as n grows past design capacity, false-positive rate climbs steeply and the guard quietly stops guarding; monitor fill ratio and rebuild bigger.
- **Memory blow-up from negative entries:** attackers minting distinct missing keys fill the cache with sentinels and evict real data; cap negative entries, use a separate pool, or lean on the bloom layer.
- **Leaking existence:** in security-sensitive systems, distinguishable "definitely absent" responses can aid enumeration; consider uniform responses where that matters.

## Interview follow-ups

**Q: Cache penetration vs breakdown vs avalanche?** A: Penetration is queries for non-existent keys bypassing cache; breakdown is a hot key expiring under load; avalanche is many keys expiring together. Negative caching/bloom filters address penetration specifically.

**Q: Why not just negative-cache everything?** A: It only helps repeated missing keys; random-ID probing creates a fresh key each time, so every request still reaches the database — that is the bloom filter's job.

**Q: Bloom filter says present but DB says absent — bug?** A: No, that is a false positive by design; handle it by returning not-found and negative-caching. The dangerous direction is filter says absent for a real key, which means the filter was not maintained.

**Q: How do you size a bloom filter?** A: Choose acceptable false-positive rate, derive bits per key (~10 bits for ~1%), multiply by expected key count with growth headroom, and plan rebuilds before saturation.

**Q: What TTL for negative entries?** A: Short — tens of seconds to a few minutes — balancing database protection against hiding newly created entities; always invalidate explicitly on creation.

## Deep dive — derivations, edge cases and decision rules

The Bloom guard's mathematics follows from bit occupancy. Inserting $n$ keys with $k$ hash functions into $m$ bits leaves a given bit unset with probability approximately $e^{-kn/m}$, so a non-member passes only if all $k$ of its bits happen to be set, giving false-positive rate $p \approx (1 - e^{-kn/m})^k$. Minimising over $k$ yields $k = (m/n)\ln 2$ and the compact result $p \approx 0.6185^{m/n}$: each additional bit per key multiplies the false-positive rate by about 0.62, so going from 8 to 16 bits per key cuts false positives roughly fiftyfold. The same derivation shows the saturation cliff — as $n$ grows beyond design capacity at fixed $m$, occupancy rises and $p$ climbs superlinearly, so a filter sized exactly for today's key count is already degrading. Negative caching obeys a different equation: it converts repeated misses for the same key into hits, so its benefit depends on repeat rate within the negative TTL, while its cost is the stale-absence window, expected to hide a newly created entity for half the TTL on average if creation is uniform in time and no invalidation occurs.

$$p \approx \left(1 - e^{-kn/m}\right)^k, \qquad k_{opt} = \frac{m}{n}\ln 2, \qquad p_{min} \approx 0.6185^{m/n}$$

Hypothetical second example: an API-key lookup service holds 60 million valid keys and faces credential-stuffing probes at 45,000/s, almost all invalid. A Bloom filter at 12 bits per key needs $60 \times 10^6 \times 12 / 8 = 90$ MB and yields $p \approx 0.6185^{12} \approx 0.3\%$, so about 135 probes/s reach the database — trivially absorbed and negative-cached. Sensitivity: shrinking to 8 bits per key saves 30 MB but raises false positives to about 2.1%, roughly 950 database queries/s, still survivable yet seven times worse for a modest saving. Growth is the sharper risk: if valid keys double to 120 million without resizing, bits per key halves to 6 and false positives jump to about 5.6%, over 2,500 queries/s, while fill-ratio monitoring would have warned months earlier. Negative caching alone, by contrast, does almost nothing here because each probed key is distinct; it earns its place on the legitimate path, where a deleted key retried by a buggy client would otherwise cost a database query per retry.

Edge cases are about synchronisation and adversarial adaptation. A filter built from a snapshot but not fed by the write path rejects new keys — false negatives the design promises never occur — so insertion must happen before or atomically with the key becoming visible, ideally via the same change stream that populates the cache. Deletions cannot be removed from a plain filter, so churn-heavy keyspaces accumulate false positives until rebuild; counting or cuckoo filters trade memory for deletability. Attackers who learn the guard exists can probe for keys that pass it, though finding false positives by brute force still costs them about $1/p$ probes per pass. Negative entries themselves are an attack surface: minting distinct missing keys fills cache memory with sentinels and evicts real data, so cap their share or keep them in a separate pool with its own eviction. Timing and response differences between definitely-absent and maybe-present paths can leak existence information where that matters.

Decision rules: deploy a Bloom guard when non-existent-key traffic exceeds roughly 5–10% of origin capacity or shows enumeration patterns, and size it at 10–16 bits per key with at least twofold growth headroom. Monitor fill ratio and rebuild or swap filters before occupancy pushes projected false positives above the origin's spare capacity. Keep negative TTLs at 30–300 s, invalidate on creation, never negative-cache errors, and cap negative entries at a fixed fraction of cache memory. Treat filter synchronisation as a correctness requirement with the same rigour as the write path itself, including replay during rebuilds. If keyspace churn is high and deletions must take effect promptly, prefer a counting or cuckoo filter, or rely on negative caching with short TTLs instead of a guard that cannot forget.

### Sources

- [Bloom, "Space/Time Trade-offs in Hash Coding with Allowable Errors"](https://dl.acm.org/doi/10.1145/362686.362692)
- [Redis documentation](https://redis.io/docs/latest/)

## Cheat sheet

- Penetration = non-existent keys reaching DB; negative cache for repeats, bloom for random probing.
- Bloom: no false negatives, ~10 bits/key ≈ 0.8% false positives; must sync on every insert.
- Negative TTL short (30–300s), invalidate on create, never cache errors as absence.
- Watch filter fill and negative-entry memory; rebuild/swap filters atomically.
