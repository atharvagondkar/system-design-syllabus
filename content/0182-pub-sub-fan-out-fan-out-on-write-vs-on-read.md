---
title: Pub/sub fan-out: fan-out on write vs on read
group: 9 · Real-time & geo
order: 182
---
# Pub/sub fan-out: fan-out on write vs on read

## Definition
Fan-out is delivering one publisher's content to many followers/subscribers. Fan-out on write (push) copies the content (or a reference) into each follower's inbox/feed at publish time, making reads cheap. Fan-out on read (pull) stores content once and assembles each follower's feed at read time by querying followed accounts, making writes cheap. Hybrid systems push for normal accounts and pull for celebrities with huge follower counts.

## Intuition
The trade is where to pay the multiplication. A post by someone with 100 followers: writing 100 inbox entries is trivial and reads are instant. A post by someone with 50 million followers: 50 million writes for one post, most never read, is absurd — better to fetch that account's posts at read time and merge. Every large social system converges on the hybrid because follower counts span orders of magnitude.

## Diagram

```
Fan-out on write: [Post] --> [Followers' inboxes] --> [Read: merge inbox]
Fan-out on read:  [Post] --> [Author outbox] -------> [Read: merge follows]
Hybrid: push for normal authors, pull for celebrities.
```

## How it works / Formal theory
Write path (push): post → fan-out service iterates followers → inserts (post_id, timestamp) into each follower's feed list (Redis sorted set / Cassandra partition) → reads are a single list fetch, precomputed and ranked later. Read path (pull): post stored once → feed read queries recent posts from all followed accounts (hundreds of lookups) → merge, rank, paginate. Costs:

```
push write cost  = followers(post)          read cost = O(feed page)
pull write cost  = O(1)                     read cost = O(follows x posts each)
hybrid threshold: push if followers < T (e.g. 10k-100k), pull above T
```

Celebrity posts are merged into feeds at read time from a small set of pulled accounts. Ranking complicates both: precomputed chronological inboxes still need ranking over candidates; pull gives fresh candidates but expensive gathering. Inactive followers waste push work — skip fan-out to users inactive beyond a window and rebuild their feed on return. Feed storage trims to recent N entries (e.g. 800) per user. Pub/sub messaging fan-out (chat channels, live updates) is the real-time cousin: publish to a topic, brokers/gateways deliver to current subscribers, with no per-subscriber persistence.

## Worked example
Hypothetical: 100 million daily users, average 200 follows, 50 million posts/day. Pure pull: each feed read merges 200 accounts; at 1 billion feed reads/day that is 200 billion lookups/day — infeasible without heavy caching. Pure push: average author has 200 followers, so 50M × 200 = 10 billion inbox writes/day (~116k/sec) — feasible — but the top 1,000 accounts average 20 million followers and post 5 times/day, adding 100 billion writes/day for content mostly unread. Hybrid with threshold 50k followers: push handles 99.9% of posts; feed reads merge the precomputed inbox with recent posts from the few celebrity accounts followed (average 3), adding 3 lookups per read. Inbox storage: 100M users × 800 entries × 16 bytes ≈ 1.28 TB in memory-tier storage, sharded.

Feed ranking layers on top of candidate generation: fan-out decides which posts are candidates, ranking scores them by predicted engagement, recency, and diversity. Keeping those stages separate lets ranking evolve without rebuilding fan-out, and lets the system fall back to chronological order by changing only the scoring stage.

Backpressure appears during fan-out bursts: a celebrity post in a push system creates a queue spike that delays ordinary posts. Separate queues/lanes by author class, with rate limits on fan-out workers per author, keep one viral post from starving the timeline freshness of everyone else.

## Comparisons & trade-offs

| Aspect | Fan-out on write | Fan-out on read | Hybrid |
|---|---|---|---|
| Write cost | O(followers) | O(1) | Bounded by threshold |
| Read cost | O(page) | O(follows) | O(page + celebrities) |
| Freshness | Immediate in inbox | Immediate | Immediate |
| Wasted work | Inactive followers | Repeated merging | Minimised |
| Celebrity handling | Melts | Fine | Pull for celebrities |
| Ranking flexibility | Candidates precomputed | Fresh candidates | Mixed |

## Failure modes & traps
- Pure push with celebrity accounts causing write storms and lagging feeds for everyone.
- Pushing to inactive users for months; gate fan-out on recent activity.
- Feed lists unbounded; trim to a recent window and paginate beyond it via pull.
- Deleting/editing a post that was pushed to millions of inboxes: store references, resolve content at read, tombstone centrally.
- Ranking requiring global signals that precomputed inboxes cannot see; keep candidate generation and ranking stages separate.
- Hot partitions for celebrity follower lists during fan-out iteration.

## Interview follow-ups
**Q1: Design a Twitter/X-style timeline.** Hybrid fan-out: push below follower threshold, pull celebrities at read, merge and rank, trim inboxes, skip inactive users.
**Q2: How do you choose the threshold?** Where marginal push cost (followers × write cost × unread fraction) exceeds pull cost added to reads; tune with real follower distribution and read/write ratios.
**Q3: A normal user suddenly goes viral. Transition?** Detect follower growth crossing threshold, stop pushing new posts, serve via pull; old pushed entries remain valid.
**Q4: Fan-out for a chat channel with 100k members online?** Real-time pub/sub through gateways, no per-member inbox writes; persist once, deliver to connected subscribers, catch up offline members from history.

## Cheat sheet
- Push: write O(followers), read O(page). Pull: write O(1), read O(follows).
- Hybrid threshold (~10k–100k followers) is the industry answer.
- Skip fan-out to inactive users; rebuild on return.
- Store post references in inboxes; resolve/delete centrally.
- Trim feed lists; paginate older content via pull.
- Real-time channel fan-out is pub/sub delivery, not inbox writes.
