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

## Deep dive — derivations, edge cases and decision rules

The hybrid threshold should be derived from costs, not copied from another company's blog. Let an author have $F$ followers, post at rate $p$, and let a fraction $a$ of followers be active enough to read before the entry is trimmed. Fan-out on write costs roughly $c_w F$ per post, of which only $aF$ entries are ever read. Fan-out on read moves the cost to readers: each feed read that merges this author costs $c_r$, and if each active follower reads $r$ times per post interval, pull costs $c_r a F r$ per post. Push wins while $c_w F < c_r a F r$, and the follower count cancels — what actually decides is activity and read frequency, which is why a dormant account with a million followers can be cheaper to pull than an engaged account with fifty thousand. In practice the cancellation breaks because write cost is bursty and read cost is smoothed, so peak provisioning reintroduces $F$:

$$C_{\text{push}} = c_w F, \qquad C_{\text{pull}} = c_r \, a F r, \qquad \text{push if } c_w < c_r a r$$

A second term is freshness lag under queueing. If fan-out workers process $W$ inbox writes per second and a post creates $F$ writes, the last follower receives it after about $F/W$ seconds, so a single celebrity post can delay ordinary posts queued behind it unless lanes are separated by author class. Storage likewise: $N$ users retaining $L$ entries of $b$ bytes need $NLb$ bytes before replication.

**Second hypothetical example.** Consider a professional network with 40 million daily readers, 6 million posts per day, mean 90 followers per author, and only 25% of pushed entries ever read. Pure push generates $6\text{M} \times 90 = 540$ million inbox writes daily, about 6,250 per second average, of which roughly 405 million are wasted on unread entries. Skipping followers inactive for 30 days removes, say, 40% of writes, cutting load to about 324 million per day. Sensitivity check: if mean followers double to 180 because the network densifies, push writes double to about 1.08 billion per day and inbox storage for 800 retained entries at 16 bytes grows from about 512 GB to the same per-user footprint but with faster churn, shortening the time window those 800 entries cover; if instead the read fraction halves to 12.5% while followers stay at 90, total writes are unchanged but wasted work rises to about 472 million entries daily, which argues for lowering the push threshold even though raw write volume looks identical. The two sensitivities push in opposite directions, so threshold tuning must track read fraction, not just follower counts.

Further failure modes hide in ordering and deletion. Ranking that re-scores pushed candidates can surface a post hours later after its author deleted it, unless candidate resolution checks a tombstone at read time rather than trusting the inbox entry. Follower-graph changes create asymmetry: unfollowing must stop future pushes but rarely purges existing entries, so feeds can contain posts from accounts no longer followed until trimming evicts them. A post that goes viral through reshares breaks the author-centric model, because each reshare is a new fan-out event whose audience overlaps the original, producing duplicates that deduplication at read must collapse by post ID. Replaying queued fan-out after an outage should drop entries older than the trim window, since ranking will bury them anyway.

Decision rules: if an author's active-follower read rate $ar$ is low, then pull even at modest $F$, because most pushed entries are never read. If feed reads vastly outnumber posts for a cohort, then push aggressively for that cohort, because one write amortises across many cheap reads. If a post's fan-out would occupy workers for longer than the freshness budget, then route it to a celebrity lane or pull, because head-of-line blocking taxes unrelated authors. If ranking needs signals unavailable at write time, then keep inboxes as candidate references only, because baking scores into pushed entries freezes yesterday's ranking into storage.

### Sources
- [Apache Kafka documentation — design](https://kafka.apache.org/documentation/#design)
- [Redis sorted sets documentation](https://redis.io/docs/latest/develop/data-types/sorted-sets/)

## Cheat sheet
- Push: write O(followers), read O(page). Pull: write O(1), read O(follows).
- Hybrid threshold (~10k–100k followers) is the industry answer.
- Skip fan-out to inactive users; rebuild on return.
- Store post references in inboxes; resolve/delete centrally.
- Trim feed lists; paginate older content via pull.
- Real-time channel fan-out is pub/sub delivery, not inbox writes.
