---
title: Frontend system design: virtualised infinite feed, cursor pagination and scroll restoration
group: 19 · Frontend & client system design (new)
order: 480
---
# Frontend system design: virtualised infinite feed, cursor pagination and scroll restoration

> 19.1 Frontend system design · Priority medium

## Definition

An infinite feed is a client interface that loads content in pages as the user scrolls, giving the impression of one continuous stream. Frontend system design for feeds combines four concerns: pagination that stays correct while the underlying content changes, rendering that stays fast when thousands of items have been loaded, media handling that does not jank scrolling, and navigation behaviour that restores the user's place when they return from a detail view. Backend fan-out decides which posts exist; this topic decides whether the client can present them without duplicates, gaps, memory blow-ups or lost scroll position.

Three techniques carry most of the weight. Cursor pagination anchors each page to the last seen item rather than a numeric offset. List virtualisation, or windowing, renders only the items near the viewport while preserving total scroll height. Scroll restoration saves and reapplies position, backed by a page cache so returning does not refetch from the top.

## Intuition

Offset pagination says "give me items 100 to 119". In a living feed, new posts arrive at the top and items are deleted, so by the time the user asks for the next page, item 100 is no longer the item it was. The result is duplicates the user has already seen and gaps they never see. A cursor instead says "give me the twenty items after this specific post", a bookmark that remains meaningful however much content is inserted before it.

## How it works / Formal theory

The server returns each page with an opaque cursor encoding the ordering key of the last item, typically a timestamp plus a unique identifier to break ties, sometimes signed to prevent tampering. The client stores the cursor, sends it with the next request, and appends results, deduplicating by item identifier in a set as a belt-and-braces measure against overlapping pages. Ordering must be total and stable: sorting by creation time alone is insufficient when timestamps collide, so the pair (timestamp, identifier) defines position. Cursor pagination cannot jump to page 37, which feeds do not need, and that limitation buys correctness under insertion.

Loading triggers use an IntersectionObserver watching a sentinel element near the end of the loaded content, with a root margin that prefetches before the user reaches the bottom — for example, starting the next fetch when roughly one or two viewport heights remain. A guard flag prevents concurrent page requests, and failures surface as an inline retry affordance at the point of failure rather than discarding loaded content. End-of-feed is an explicit state when the server returns no further cursor.

Virtualisation computes, from scroll position and item heights, which slice of items to render. Fixed-height items make this arithmetic trivial; variable heights require measuring rendered items and caching heights by identifier, estimating unmeasured ones. Total height is the sum of all item heights, rendered as top and bottom spacers around the window, with overscan of a few items beyond the viewport to hide pop-in during fast scrolling. Scroll restoration then has two layers: cache loaded pages and scroll offset in memory (and, where appropriate, session storage) keyed by feed identity, restore them on back navigation before paint, and re-anchor by item identifier plus offset within the item, because pixel offsets alone break when heights are re-estimated or content above changes. Browsers offer native history scroll restoration, but virtualised lists usually manage it manually since the document height is synthetic.

## Diagram

```text
Server pages (cursor = last item's (timestamp, id))
  page1 [p50..p31] cursor=c1 -> page2 [p30..p11] cursor=c2 -> ...
Client store: items[] + seen-id set + next cursor + status
  append page, drop duplicates by id, keep cursor for next fetch
IntersectionObserver on sentinel (rootMargin ~ 1-2 viewports)
  -> prefetch next page before user reaches bottom
Virtual window over items[]:
  [ spacer: height of items above window ]
  [ rendered items: viewport + overscan    ]
  [ spacer: height of items below window ]
Back navigation: restore cached pages + anchor item id + offset
```

## Worked example

Consider a hypothetical feed where each post card averages 480 pixels tall, the viewport is 900 pixels, and a keen user scrolls through 2,000 posts in a session. Rendering everything means 2,000 subtrees; at a hypothetical 40 document nodes per card, that is 80,000 nodes, with matching memory and style-recalculation cost, and scroll performance visibly degrades on mid-range phones. With virtualisation rendering the viewport plus overscan, perhaps 8 cards exist at once — about 320 nodes — regardless of whether 200 or 20,000 posts are loaded. Loaded data still grows: 2,000 post objects at a hypothetical 2 kilobytes each is 4 megabytes, acceptable, though very long sessions may trim far-away pages while keeping cursors to refetch them.

Pagination arithmetic shows the correctness gap. Suppose pages of 20, and five new posts arrive after page one loads. Offset page two requests items 20–39, but everything has shifted by five, so the user sees five duplicates from page one. Cursor page two requests items after the last seen post and returns exactly the next twenty unseen posts. Prefetch timing matters too: at a fast scroll speed of, say, 3,000 pixels per second, a root margin of 1,800 pixels buys about 0.6 seconds for the fetch, so page latency must fit within that budget or the margin must grow.

## Comparisons & trade-offs

| Approach | Correct under inserts | Random access | Client complexity | Suits |
|---|---|---|---|---|
| Offset pagination | No; duplicates and gaps | Yes, jump to any page | Low | Static tables, admin lists |
| Cursor pagination | Yes, anchored to last item | No | Moderate; opaque cursors, dedupe | Feeds, timelines, activity streams |
| Render all loaded items | N/A | N/A | Low initially | Short lists, under a few hundred items |
| Virtualised window | N/A | Scrollbar approximate with variable heights | High; height measurement, anchoring | Long feeds, chat history |
| Page cache + scroll restore | N/A | Instant back navigation | Moderate; memory and staleness policy | Any feed with detail views |

## Failure modes & traps

Duplicates from offset pagination or overlapping cursor pages, gaps from deletions, and infinite request loops when an empty page still returns a cursor are the classic data traps. Guard with identifier deduplication, a strict end-of-feed condition and a single in-flight request flag. Scroll traps include the sentinel firing repeatedly during loading, prefetch margins so small the user hits a spinner on every page, and restoration that lands a few items away because image heights were unknown when position was saved.

## Interview follow-ups

**1. Why cursor pagination rather than offset for a feed?**
Feeds change at the head, so offsets shift and produce duplicates and gaps. A cursor anchored to the last item's ordering key returns the next unseen items regardless of insertions, at the cost of random page access feeds do not need.

**2. How does virtualisation work with variable-height items?**
Measure items as they render, cache heights by identifier, estimate the rest, and position the window with spacers. Overscan hides pop-in; anchoring by item identity keeps position stable when estimates are corrected.

**3. How do you trigger loading the next page?**
An IntersectionObserver on a sentinel near the end, with a root margin of one to two viewport heights for prefetching, a single in-flight guard, inline retry on failure and an explicit end-of-feed state.

**4. How does scroll restoration work on back navigation?**
Cache loaded pages, cursor and an anchor of item identifier plus intra-item offset; restore before paint on return, then adjust once real heights are known. Pixel offset alone is fragile under virtualisation.

**5. How do you prevent duplicate posts?**
Cursor pagination by design, plus client-side deduplication by identifier when appending, since ranking changes or retries can still overlap pages.

## Mastery check

- Demonstrate, with a small example, how offset pagination duplicates items after insertions and how a cursor avoids it.
- Compute rendered node counts with and without virtualisation for a long session and state when virtualisation is unnecessary.
- Explain sentinel prefetching, root margin sizing against scroll speed and fetch latency.
- Describe scroll restoration by anchor identity, including what breaks if only pixel offset is stored.

## Sources

- Shivashankar, Frontend System Design Part 3 post (related post in the same series) — [source post](https://www.linkedin.com/posts/shivashankar08_frontendsystemdesign-systemdesign-frontenddeveloper-activity-7487484478743814145-cB_f)
