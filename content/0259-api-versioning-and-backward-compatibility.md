---
title: API versioning and backward compatibility
group: 13 · Architecture patterns
order: 259
---
# API versioning and backward compatibility

## Definition
API versioning is how an API evolves without breaking existing clients: identifying which contract a request expects (URL path, header, media type) and honouring it while the implementation moves on. Backward compatibility is the discipline that minimises version bumps: additive changes (new optional fields, new endpoints) are compatible; removing/renaming fields, tightening validation, changing semantics or error shapes are breaking. The real subject is contract management over years — deprecation policy, client telemetry, expand-contract migrations — because APIs with external or mobile clients cannot be changed in lockstep.

## Intuition
Internal services you deploy together can change contracts freely; public APIs and mobile apps in the wild cannot. A field renamed today breaks app versions users will run for another year. Versioning strategy is therefore a promise about time: how long old contracts live, how clients learn of changes, and how the provider measures who still depends on what before removing anything.

## Diagram

```
[Clients v1] --> [API v1] --+
[Clients v2] --> [API v2] --+--> [Shared core]  additive changes safe;
                             deprecate with telemetry per client version
```

## How it works / Formal theory
**Versioning mechanisms.** URL path (`/v1/orders`): explicit, cacheable, easy to route, but versions the whole API surface and invites copy-paste implementations. Header/media-type (`Accept: application/vnd.example.v2+json`, Stripe-style date versions `Stripe-Version: 2024-06-20`): cleaner URLs, finer granularity, harder to test/cache/debug. Query parameter: simple, pollutes caches/logs. No explicit version with strict additive-only evolution (evolving API): works with disciplined compatibility and tolerant readers, until a genuinely breaking change forces the issue. Internal gRPC/protobuf uses field-number compatibility rules: never reuse field numbers, reserve removed ones, additive fields are safe.

**Compatibility rules.** Safe: add optional response fields, add endpoints, add optional request parameters with defaults, widen accepted values. Breaking: remove/rename fields, change types, make optional required, tighten validation, change error format/codes, change semantics of existing values (status enum meanings), change pagination/ordering guarantees. Clients must be tolerant readers: ignore unknown fields, handle unknown enum values gracefully — contract tests (consumer-driven, Pact-style) verify both sides.

**Lifecycle.** Announce → deprecate (headers `Deprecation`/`Sunset`, docs, direct outreach to heavy users) → measure usage per version/client → brownouts (brief scheduled failures to surface hidden dependencies) → removal. Telemetry per API key/client version tells you exactly who breaks; without it, deprecation is guesswork. Implementation strategy: one codebase with version-aware serialisation/translation at the edge (anti-corruption layer) beats maintaining parallel v1/v2 stacks; expand-contract for data: add new field, dual-write/backfill, migrate readers, remove old.

**Semantics versioning traps.** Behavioural changes behind identical schemas (rounding rules, default sort, timezone handling) break clients invisibly; treat semantic changes as breaking and version or flag them. Error contracts matter as much as success shapes; clients code against error codes.

## Worked example
Hypothetical: a payments API serves 4,000 integrators; v1 is 3 years old, v2 launched 8 months ago with a restructured error format and idempotency requirements. Telemetry shows v1 still carries 22% of volume from 310 integrators, top 10 accounting for 80% of that. Deprecation plan: 12-month sunset announced, migration guide plus sandbox, monthly usage reports to v1 integrators, `Sunset` headers on v1 responses, two 1-hour brownouts in month 9–10 with advance notice, dedicated support for top integrators. Implementation: single service, v1 translation layer at gateway mapping error formats, so security fixes land once. Success criterion is measured: v1 volume below 0.1% before removal, with contractual exceptions handled explicitly rather than discovering them via outage.

## Comparisons & trade-offs
| Mechanism | Explicitness | Granularity | Cache/debug | Fits |
|---|---|---|---|---|
| URL path /v1 | High | Whole API | Easy | Public REST APIs |
| Header/media type | Medium | Per-resource possible | Harder | Mature API programmes |
| Date version (Stripe-style) | High | Whole API, dated | Medium | Long-lived public APIs |
| Additive-only, no version | Low | Field-level | Easy | Internal, tolerant clients |
| Protobuf field rules | Schema-level | Field-level | N/A | gRPC/internal services |

## Failure modes & traps
- **Breaking changes labelled minor**: renamed fields, tightened validation, changed error shapes shipped without version bump.
- **Semantic changes behind identical schema** — rounding, defaults, ordering — invisible to schema diffing.
- **Deprecation without telemetry**: removing versions while unknown clients still depend on them.
- **Parallel version stacks** diverging until security fixes land in one and not the other.
- **Clients as strict readers** crashing on unknown fields/enum values, making additive change breaking in practice.
- **Versioning every internal API** deployed in lockstep, paying contract overhead for no independence.

## Interview follow-ups
**Q: URL or header versioning?** A: URL for explicitness, caching, and debuggability in public REST; header/date versions for finer control in mature programmes. Consistency and lifecycle discipline matter more than the mechanism.

**Q: What counts as breaking?** A: Removing/renaming/retyping fields, tightening validation, changing error contracts or semantics/defaults. Additive optional fields and new endpoints are safe if clients are tolerant readers.

**Q: How do you retire a version safely?** A: Telemetry per client/version, announced sunset with headers and outreach, migration support, brownouts to surface hidden use, removal only below a measured usage threshold.

**Q: One codebase or parallel stacks per version?** A: One implementation with translation/serialisation at the edge. Parallel stacks diverge and double security/maintenance cost.

**Q: Protobuf/gRPC compatibility rules?** A: Never reuse field numbers, reserve removed fields, add optional fields freely, do not change field types/wire formats. Schema registry enforces in CI.

## Cheat sheet
- Additive = compatible; remove/rename/retype/tighten/semantic change = breaking, needs version.
- Tolerant readers: clients ignore unknown fields and enum values; contract tests enforce.
- Version via URL/header/date; one implementation + edge translation, not parallel stacks.
- Deprecate with telemetry, Sunset headers, outreach, brownouts; remove below measured threshold.
- Expand-contract for data; error contracts and semantics are part of the API.
