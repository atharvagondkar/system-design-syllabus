---
title: Social feed / timeline family
group: 16 · Case playbooks & pattern recognition
order: 320
---
# Social feed / timeline family

## Prompt, objective, constraints
Design a social feed/timeline: users follow accounts, publish posts, and read a ranked or chronological home timeline. Objective: fan-out strategy under power-law follower distributions, timeline storage, ranking, and freshness. Constraints: feed reads dominate writes by orders of magnitude; celebrity accounts break naive push; users expect their own post visible immediately and new posts from followees within seconds.

## Clarifying questions
Chronological or ranked feed? Follower distribution and celebrity threshold? Media in posts or text only? Feed size/depth (how far back)? Freshness SLO for new posts? Deletion/edit propagation? Multi-region and availability target? Notifications and search in scope or separate?

## Structure
Write path: post service → post store → fan-out service → timeline caches (per-user lists) → notification triggers. Read path: feed service merges precomputed timeline with pull-merged celebrity posts, hydrates post content, applies ranking/filtering (blocks, mutes, seen-state). Supporting: social graph store, media pipeline + CDN, ranking model service, async counters.

## Diagram

```
[Post] --fan-out on write--> [Followers' timelines] --+
[Post] --celebrity: pull at read----------------------+--> [Rank/merge]
                                                              |
                                                              v
                                                        [Home feed]
```

## Quantified model solution
Hypothetical: 200M DAU, 500M posts/day, feed reads 20B/day (100/user/day). Reads ≈ 231k QPS average, ~700k peak; writes ≈ 5.8k posts/s. Median followers 150; mean much higher due to celebrities. Pure push fan-out: 500M × 150 ≈ 75B timeline inserts/day ≈ 870k inserts/s — heavy but shardable; the killer is variance: one post from a 50M-follower account is 50M inserts. Hybrid: push for accounts under, say, 100k followers; celebrity posts are pull-merged at read time from a per-author recent-posts list, so read merges at most a few dozen celebrity lists. Timeline storage: cap each timeline at 800 post IDs; 200M users × 800 × 8 B ≈ 1.28 TB plus overhead in Redis-like storage, sharded by user; inactive users' timelines expire and rebuild on return.

Ranking: candidate pool = timeline entries + recommended content; score with a model (recency, affinity, predicted engagement) in tens of ms; chronological mode is the same pipeline with time sort. Read-your-writes: author's own post inserted into their timeline synchronously or merged at read. Counters (likes) are eventual, sharded, and hydrated asynchronously so a viral post does not hot-spot one row. Post content stored once, referenced by ID in timelines; hydration via cache with high hit ratio for hot posts.

Feed quality measurement needs holdouts that ranking changes cannot contaminate: a small percentage of users pinned to a stable policy for weeks reveals retention effects that session engagement hides. Integrity systems run in the same path — spam and abuse classifiers score posts at write time, and enforcement actions (demote, remove, suspend) propagate as read-time filters so a viral harmful post can be suppressed without rewriting millions of timelines. Stories/ephemeral formats reuse the fan-out machinery with TTLs and seen-state instead of ranking. Finally, feed debugging tooling — why was this post shown, which candidate source, what score components — is a first-class requirement, because ranking incidents are otherwise undebuggable.

## Comparisons & trade-offs
| Strategy | Wins when | Loses when |
|---|---|---|
| Push (fan-out on write) | read-heavy, modest followers | celebrity bursts, inactive-user waste |
| Pull (fan-out on read) | huge follower counts, sparse reads | read latency, repeated merge cost |
| Hybrid push/pull | power-law graph (the usual case) | complexity, two freshness paths |
| Chronological | predictability, trust, simplicity | engagement, spam exposure |
| Ranked | engagement, discovery | opacity, feedback loops, compute |
| Precomputed timeline cache | p99 latency at scale | memory cost, invalidation on delete |

## Scaling and cloud mapping
Shard timelines and graph by user ID; fan-out workers consume a queue partitioned by author to smooth bursts, with backpressure that delays low-priority fan-out rather than dropping posts. AWS: DynamoDB/ElastiCache for timelines, Kinesis/Kafka (MSK) for fan-out, S3+CloudFront media. GCP: Bigtable/Firestore, Memorystore, Pub/Sub/Dataflow. Azure: Cosmos DB, Azure Cache for Redis, Event Hubs. Multi-region: replicate post store asynchronously; timelines regional, rebuilt from graph + posts; accept seconds of cross-region feed lag.

## Failure modes & traps
Celebrity post melting fan-out workers and delaying everyone (mitigate: pull threshold, per-author rate smoothing). Deleted/private posts lingering in precomputed timelines — filter at read against post status, and purge asynchronously. Inactive users consuming fan-out writes forever — skip or expire dormant timelines. Ranking feedback loops narrowing content. Hot post hydration stampede. Graph store hot partition for celebrity follower lists — paginate and cache counts approximately.

## Interview follow-ups
**Q: Where set the celebrity threshold?** A: From insert capacity: if one post's fan-out exceeds a set share of worker throughput or freshness SLO, pull-merge it; commonly 10k-1M followers.
**Q: New user, empty feed?** A: Onboarding follows, popular/recommended content, location/topic suggestions until graph fills.
**Q: Post visibility privacy change?** A: Read-time authorisation check on hydration; timeline entries are hints, not permissions.
**Q: Feed freshness during fan-out backlog?** A: Prioritise active users and recent posts; pull-merge recent followee posts at read as a freshness bridge.
**Q: Ranking model down?** A: Fall back to chronological merge; feed availability must not depend on the ranker.

## Rubric & closing
Strong answers quantify fan-out with the follower distribution, choose hybrid with a derived threshold, cap timeline storage, and handle deletion/privacy at read. Closing: "Posts are stored once and fanned out to per-user timeline caches for normal accounts; celebrity posts merge at read time, bounding write bursts. Reads hydrate and rank a capped candidate set, counters are eventual, and privacy is enforced on every read. The system scales by sharding timelines and smoothing fan-out through queues, degrading to chronological order if ranking fails."

## Cheat sheet
- Hybrid fan-out: push below threshold, pull-merge celebrities at read.
- Timeline cap ~800 IDs; 200M users ≈ 1.3 TB raw IDs.
- Reads:writes often 40:1 or more; precompute for reads.
- Privacy/deletion enforced at hydration, not trusted from timeline.
- Ranker failure → chronological fallback; feed never hard-depends on ML.
