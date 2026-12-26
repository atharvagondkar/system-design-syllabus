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

## Cheat sheet
- Hear verbs: follow→fan-out, reserve→atomic hold, transfer→ledger, prefix→index, nearby→spatial.
- Four questions: access patterns, invariants, scale shape, latency/consistency per operation.
- Name the dominant hard part; spend depth there, standard elsewhere.
- Estimation shape follows the archetype (fan-out, bytes, transactions).
- The twist modifies one block — identify which, and design for it explicitly.
