---
title: Whiteboard diagramming discipline
group: 1 · Interview method & communication
order: 17
---
# Whiteboard diagramming discipline

> 1.3 Architecture narration & deep dives · Priority P1

## Definition

Whiteboard diagramming discipline is the set of conventions that keep an architecture sketch legible and unambiguous as it grows: consistent shapes for clients, services, queues and stores; labelled arrows showing direction, protocol and sync/async nature; grouping by tier or region; and annotations for scale, ownership and failure boundaries.

## Intuition

The diagram is shared memory for the interview. A legible one lets the interviewer follow your reasoning, spot the crux, and ask precise questions; a tangle of unlabelled boxes forces them to guess, and guesses rarely favour the candidate. Discipline also helps the designer: drawing a labelled arrow is a commitment that exposes missing pieces — an arrow into a queue with no consumer, a cache with no fill path.

## Diagram

```text
+----------------------------------------------------------+
| Client --> LB --> Service --> Cache --> DB   (main flow) |
|                     |                                    |
|                     +--> Queue --> Worker  (async path)  |
|  Labels: QPS, p99, consistency on each arrow             |
|  Inset box: deep dive detail, drawn only when asked      |
+----------------------------------------------------------+
```

## How it works / Formal theory

Adopt a small, consistent vocabulary and state it once:

```text
[ rectangle ]  service / process        (( cylinder ))  database/store
{ rounded }    queue / log              < diamond >     decision / LB
--- arrow ---> synchronous call         - - dashed - -> async/event flow
==== double == replicated / data sync   [ dashed box ]  region/AZ boundary
```

Layout rules: flow left to right (client → edge → services → data), async paths below the request path, regions as enclosing boxes. Leave white space around the crux for deep-dive expansion; cramming the HLD into a corner starves the part that earns marks.

Label every arrow with verb + protocol + payload where it matters: `POST /posts (HTTPS)`, `publish post_created`, `SQL upsert`. Annotate components with the numbers from estimation: `app tier 30k QPS`, `primary writes 8k/s`, `cache hit 95%`. Mark ownership: the service that writes a store gets the solid arrow; readers get dashed.

Evolve the diagram in passes rather than redrawing: pass 1 request path only; pass 2 async path; pass 3 failure/scale annotations (replicas, partitions, second region). Erasing is expensive in time and attention; additions in a different colour or corner (deep-dive inset) preserve the main story.

```text
client -> CDN -> LB -> [API svc] --SQL--> ((primary DB)) ==repl==> ((replica))
                          |  \--cache--> [Redis]
                          |   - -publish- -> {queue} -> [workers] -> ((search idx))
                          +-- annotation: 30k QPS peak, p99 200 ms
```

## Worked example (hypothetical)

Hypothetical chat design sketched in three passes. Pass 1 (2 minutes): client ⇄ WebSocket gateway → message service → partitioned message store; presence in Redis. Pass 2: async path — message service publishes to delivery queue; push-notification worker for offline users; media via object storage + CDN, referenced by URL in messages. Pass 3 annotations: gateway fleet holds 10M concurrent connections (~10k–50k per node → 200–1,000 nodes, hypothetical), message store partitioned by conversation_id, ordering via per-conversation sequence numbers.

The interviewer can now point at any arrow and ask a precise question, and the candidate can answer by tracing. Compare a single-pass sketch with fifteen boxes and crossing arrows: even if the same system is intended, the reasoning is invisible and ungradeable.

## Comparisons & trade-offs

| Practice | Benefit | Cost |
|---|---|---|
| Consistent shapes/labels | Instant readability | Seconds to state legend |
| Left-to-right flow, async below | Request path obvious | Async feedback loops need care |
| Numbers on components | Quantitative credibility | Clutter if overdone |
| Deep-dive inset box | Main diagram stays clean | Must keep inset consistent |
| Full redraw for neatness | Pretty board | Minutes lost, story interrupted |

## Failure modes & traps

- **Unlabelled arrows**: direction and sync/async unknown; half the design is ambiguous.
- **Box soup**: every component same shape; stores, queues and services indistinguishable.
- **No boundaries**: regions/AZs unmarked, so failure discussion has no referent.
- **Diagram ahead of narration**: drawing silently for minutes; narrate while drawing.
- **Cramped crux**: no room to expand the deep dive where detail belongs.

## Interview follow-ups

**Q: Virtual whiteboard vs physical — differences?**
A: Same discipline; use text labels generously since handwriting legibility varies, and keep a written assumptions list beside the diagram.

**Q: How much detail per box?**
A: Name, role, scale number; internals only in the deep-dive inset.

**Q: Interviewer asks about a component you have not drawn?**
A: Add it in place with labelled arrows; show where it attaches rather than describing it in the abstract.

**Q: When do you redraw?**
A: Almost never; annotate, inset, or start a second board for the deep dive.

**Q: What annotations matter most?**
A: QPS/latency per tier, partition keys on stores, sync vs async arrows, region boundaries.

## Deeper mechanics

Diagramming also has a collaborative dimension: the board is where interviewer and candidate negotiate the design, so invite annotation — "shall I expand the fan-out piece here?" — and incorporate their additions visibly rather than defending the original sketch. When a component is replaced during discussion, cross it out and draw the successor beside it instead of erasing; the visible history shows reasoning evolution and prevents confusion about which version is current. Colour, if available, should encode meaning consistently (for example one colour for the request path, another for async, a third for failure annotations), not decoration. In remote interviews, typed labels beat handwriting for legibility, and a short written legend plus assumptions list beside the diagram compensates for the lack of shared physical pointing. Finally, photograph or snapshot the board mentally before wrap-up: the summary should walk the diagram left to right, and candidates who cannot navigate their own sketch lose the closing minutes to searching it.

## Deep dive — derivations, edge cases and decision rules

A diagram is a graph, and its legibility degrades with edge crossings and unlabelled edges rather than with box count alone. If a sketch has $V$ components and $E$ arrows, the reader must resolve each arrow's direction, protocol, and synchrony; an unlabelled arrow forces a guess among several interpretations, and guesses compound multiplicatively across the graph. Layout is therefore an optimisation: arrange components so the dominant request path is a straight left-to-right chain, place asynchronous branches below it, and enclose failure domains so that containment is visible without labels. The information-theoretic view helps prioritise: an annotation earns its space if it removes ambiguity the interviewer would otherwise have to ask about — partition keys, sync versus async, ownership of writes, and the scale number per tier remove the most ambiguity per word written.

$$\text{ambiguity} \approx \sum_{\text{arrows}} \log_2(\text{plausible interpretations}), \qquad \text{label value} = \frac{\text{ambiguity removed}}{\text{words written}}$$

Abstraction level is the second derivation. A useful sketch mixes exactly two levels: the system-context level (clients, edge, services, stores, external dependencies) on the main board, and one component's internals in an inset during the deep dive. Mixing levels on one plane — drawing individual database shards beside the CDN — destroys the reader's ability to tell what is a tier and what is an instance. Replication is drawn as a multiplier or a double arrow, not as twelve boxes; partitioning is drawn as a key annotation on one store, not as a grid. The C4 model's discipline of separate context, container, and component views formalises this: each view answers one class of question, and the interview board should switch views deliberately rather than blend them.

**Second worked example (hypothetical).** Imagine a hypothetical design for a collaborative document editor sketched badly first: fourteen boxes in a ring, arrows crossing the centre, the operational-transform engine drawn inside the database cylinder, presence, comments, and export all pointing at one another. The interviewer cannot tell which path a keystroke takes. Redrawn with discipline, the main flow is one horizontal chain — client, WebSocket gateway, document service, operation log — with presence branching below to a Redis tier, export branching below to a queue and worker, and a dashed region boundary around the service tier only. Numbers annotate the chain: 2M concurrent editors, operations at 5/s per active document, log partitioned by document ID. The inset, drawn only when the interviewer probes conflict resolution, shows two clients' operations being transformed against the log's sequence. Sensitivity to audience: for a storage-focused interviewer the inset becomes the log's compaction scheme instead, but the main chain never changes — stability of the top-level view is what lets the conversation move without reorientation cost.

Edge cases arise when the system genuinely has feedback loops: cache invalidation flowing backward, control planes configuring data planes, clients syncing bidirectionally. The discipline is to draw the loop explicitly but route it around the main chain, labelling it as control or invalidation traffic so it is not mistaken for request flow. Multi-region designs tempt candidates to draw the whole system twice; drawing one region in full and the second as a mirrored outline with replication arrows labelled by mode and lag preserves legibility. Security boundaries — where untrusted input becomes trusted, where encryption terminates — deserve a visible line, because several follow-up questions attach exactly there. Colour is an edge case in remote tools: if colour encodes meaning, a legend must exist, since the interviewer may be viewing in grayscale or with colour-vision deficiency.

Decision rules: state the legend once — shapes, solid versus dashed, boundary meaning — then never violate it. Every arrow gets a verb; every store gets its partition key and owner; every tier gets one scale number. Reserve roughly a third of the board for the deep-dive inset before drawing anything. Draw in passes matching narration, never silently for more than a few seconds. When a component is replaced mid-discussion, cross it out visibly rather than erasing, preserving the reasoning trail. If the board needs a redraw to stay legible, the layout failed earlier; annotate and inset instead, and spend saved minutes on substance.

### Sources

- Simon Brown, The C4 model for visualising software architecture: https://c4model.com/
- Amazon Web Services, Well-Architected Framework, operational excellence pillar: https://docs.aws.amazon.com/wellarchitected/latest/framework/operational-excellence.html

## Cheat sheet

- Shapes: rectangle service, cylinder store, rounded queue, dashed region.
- Solid = sync, dashed = async; label arrows with protocol + payload.
- Flow left→right; async below; leave space at the crux.
- Annotate QPS, latency, partition keys, ownership.
- Three passes: request path, async path, scale/failure; narrate while drawing.
