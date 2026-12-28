---
title: Mapping prompt archetypes to building blocks
group: 16 · Case playbooks & pattern recognition
order: 311
---
# Mapping prompt archetypes to building blocks

## Definition
Mapping prompt archetypes to building blocks is the skill of recognising which canonical system a novel interview prompt really is — feed, chat, booking, ledger, search, media pipeline, rate limiter — and assembling its known components before inventing anything. Most prompts are recombinations: a "design a fitness app" prompt is ingestion plus time-series storage plus a feed; "design a ticket marketplace" is inventory contention plus payments plus search. The mapping is done from access patterns and invariants, not from the product's surface story.

## Intuition
Experienced designers hear verbs, not nouns. "Users follow each other and see updates" means fan-out, whatever the app is called. "Only one buyer can get this seat" means atomic reservation. "Money must never be created or lost" means a ledger. Once the verb pattern is named, the hard parts, data model, and failure modes come with it, and interview time goes to the twist that makes this prompt different rather than rediscovering basics.

## Diagram

```
[Prompt] --> [Entities + invariants + scale shape] --> [Archetype match]
                                                              |
                                                              v
                                              [Building blocks + hard part]
```

## How it works / Formal theory
Decompose the prompt into four questions. (1) What are the entities and their access patterns — read/write ratio, key distribution, query shapes? (2) What invariants must hold — uniqueness, ordering, no-oversell, exactly-one-owner? (3) What is the scale shape — QPS, payload size, fan-out factor, retention? (4) What latency and consistency does each operation need? Then match against archetypes:

```
feed/timeline      -> fan-out on write vs read, celebrity hybrid
chat/messaging     -> connection tier, per-conversation ordering, offline sync
booking/inventory  -> atomic decrement, holds with TTL, idempotent confirm
payments/ledger    -> double-entry, idempotency keys, reconciliation
search/typeahead   -> inverted index / trie, ranking, prefix caching
media upload       -> chunked resumable upload, async transcode, CDN
rate limiting      -> counters, token bucket, distributed approximation
metrics/analytics  -> append-only ingest, rollups, columnar query
geo/matching       -> spatial index (geohash/S2/H3), candidate pruning
notifications      -> queue, provider fan-out, preference + dedupe
```

A prompt usually combines two or three archetypes with one dominant hard part. State the mapping explicitly ("this is booking inventory with a search front end; contention is the crux"), then spend depth there and keep the rest standard. The twist — offline-first, multi-region active-active, extreme hot key, strict audit — modifies one block; name which block it stresses. Estimation follows the archetype: fan-out prompts estimate writes × followers, media prompts estimate bytes and egress, ledger prompts estimate transactions and reconciliation volume.

Building blocks themselves compose in layers: edge (CDN, gateway, rate limit), stateless services, queues/streams, storage chosen per access pattern (relational for invariants, KV for point lookups, object for blobs, index for search, columnar for analytics), and caches placed where read skew justifies them. Drawing the same layered skeleton every time, then specialising, prevents the blank-page stall and makes omissions visible.

## Worked example
Hypothetical prompt: "Design a system for booking coworking desks by the hour." Mapping: inventory/booking archetype (a desk-hour is a seat; no double-booking invariant) + search (by city, amenities, time) + payments. Dominant hard part: atomic reservation under contention for popular locations at 9 a.m. Design: relational store with a unique constraint on (desk_id, hour_slot), hold rows with 5-minute TTL, idempotent confirm with payment reference, search index fed by change-data-capture, availability cache invalidated on booking events. Estimation: 50 cities × 200 desks × 12 slots = 120k desk-hours/day; reads (search) 100× writes. The archetype supplied the invariant, the hold pattern, and the estimation shape within minutes.

## Comparisons & trade-offs
| Signal in prompt | Archetype | First building block | Watch out for |
|---|---|---|---|
| follow / subscribe / timeline | feed | fan-out strategy | celebrity hot key |
| one-of-one, seats, slots | booking | atomic hold + TTL | oversell race |
| balances, transfers | ledger | double-entry + idempotency | partial failure |
| prefix, relevance, filters | search | inverted index | freshness vs ranking cost |
| large files, playback | media | chunked upload + CDN | egress cost |
| nearby, drivers, ETA | geo matching | spatial index | boundary effects |
| counts, dashboards | analytics | ingest + rollups | late/out-of-order data |
| abuse, quotas, fairness | rate limiter | token bucket counters | distributed accuracy |

## Failure modes & traps
Forcing a prompt into the wrong archetype — treating a ledger like a CRUD app, or a booking system like a feed — produces a design that is fluent and wrong at the invariant. The opposite trap is archetype blindness to the twist: the prompt's unusual constraint (offline sync, regulatory audit, 100× burst) is where differentiation lives. Listing blocks without connecting them to access patterns ("we'll use Kafka and Redis") signals pattern-matching without reasoning; every block should answer a stated requirement. Finally, mapping only the happy path and skipping the archetype's known failure modes — hot partitions for feeds, double-spend for ledgers — wastes the free depth the archetype provides.

## Interview follow-ups
**Q: Prompt you have never seen — first move?** A: Extract entities, invariants, scale shape, and consistency needs; match verbs to archetypes; state the mapping and the dominant hard part.
**Q: Two archetypes conflict (search freshness vs booking atomicity)?** A: Separate the paths: search index eventually consistent for discovery, transactional store authoritative at reservation time.
**Q: How do you avoid sounding templated?** A: Use the archetype for structure, then quantify with this prompt's numbers and address its specific twist and failure modes.
**Q: When is a custom design justified over the archetype?** A: When a stated constraint breaks the archetype's assumptions — e.g. offline-first invalidates server-authoritative ordering.
**Q: What if scale is tiny?** A: Say so and design simply; archetype recognition includes recognising when one database suffices.

## Deep dive — derivations, edge cases and decision rules

### Archetype choice as a contention calculation
Mapping a prompt to an archetype becomes rigorous when the dominant invariant is priced. For booking-like prompts, conflict probability depends on how many users contend for the same slot within the hold window. If requests for a particular slot arrive as a Poisson process with rate $\lambda$ and a hold lasts $h$ seconds, the chance another request arrives during the hold is:

$$P(\text{contention})=1-e^{-\lambda h}$$

At $\lambda=0.01$ requests/s for a slot and $h=300$ s, contention probability is about $95\%$ for that hot slot, even if average utilisation across all slots is low. The archetype is therefore determined by the hottest key, not mean load. Feed prompts have the analogous fan-out identity: write cost scales with followers, read cost with followees scanned, and the crossover is where posts $\times$ followers equals reads $\times$ followees. Ledger prompts are identified by conservation invariants rather than volume; even ten transactions per second need double-entry thinking if money must not appear or vanish. Naming the archetype is thus a claim about which equation governs the design.

### Restaurant waitlist, varying hot-spot concentration
Take a hypothetical prompt: design a waitlist for popular restaurants. Superficially it resembles a queue, but mapping by verbs reveals three archetypes: booking inventory for table slots, notifications when a table frees, and geo search for nearby restaurants. Suppose $2{,}000$ restaurants each release $40$ tables on a Friday evening, giving $80{,}000$ slots, while $300{,}000$ diners attempt bookings. Average demand is $3.75$ diners per slot, already contentious. Sensitivity to concentration is decisive: if the top $5\%$ of restaurants attract $50\%$ of demand, their $4{,}000$ slots face $150{,}000$ attempts, or $37.5$ per slot, so atomic holds with short TTLs and fair queueing dominate. The remaining restaurants average under two attempts per slot and could use simpler first-come logic. Search traffic might be $20\times$ booking writes, yet it is not the hard part because stale availability in search is tolerable if reservation revalidates. The design spends complexity on the hot inventory path and keeps discovery eventually consistent.

### Mis-mapping traps in unfamiliar prompts
Surface nouns mislead: a “social” app for surgeons sharing case notes may be a compliance and access-control system, not a feed. Conversely, a plain CRUD prompt can hide a ledger if balances, credits, or quotas must be conserved. Real-time collaboration looks like chat until convergence under concurrent edits becomes the invariant, at which point operational transformation or CRDTs matter. Analytics prompts can secretly be billing systems if counts determine invoices, raising accuracy requirements. Offline-first twists invalidate server-authoritative archetypes for ordering and conflict resolution. Scale can also flip the mapping: a rate limiter for one API key is a counter, but for millions of tenants with fairness guarantees it becomes a distributed approximation problem. Finally, regulatory audit requirements can turn an ordinary event log into the primary product surface.

### Rules for committing to a mapping
If an invariant forbids double-allocation, negative balances, or duplicate identity, then start from booking, ledger, or uniqueness archetypes regardless of product story. If the hottest key receives over $100\times$ mean traffic, then design for that key explicitly with partitioning, queueing, or read-time merge. If reads outnumber writes by more than $50:1$ and staleness is tolerable, then favour precomputation, caching, and fan-out on write. If writes dominate and each write touches many readers, then favour pull models and accept read cost. If the twist breaks an archetype assumption, such as offline operation or multi-region active-active writes, then state which block changes and keep the rest standard. If estimated scale fits one database with headroom, then say so and spend remaining effort on correctness rather than distributed machinery. If two archetypes conflict, then separate authoritative and discovery paths instead of forcing one consistency model.

### Sources
- [AWS Architecture Center](https://aws.amazon.com/architecture/)
- [Google SRE book](https://sre.google/sre-book/table-of-contents/)

## Cheat sheet
- Hear verbs: follow→fan-out, reserve→atomic hold, transfer→ledger, prefix→index, nearby→spatial.
- Four questions: access patterns, invariants, scale shape, latency/consistency per operation.
- Name the dominant hard part; spend depth there, standard elsewhere.
- Estimation shape follows the archetype (fan-out, bytes, transactions).
- The twist modifies one block — identify which, and design for it explicitly.
