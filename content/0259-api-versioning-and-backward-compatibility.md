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

## Deep dive — derivations, edge cases and decision rules

**Compatibility as a set-inclusion problem.** An API version defines the set of requests it accepts and the set of responses clients can handle. A change is backward compatible for existing clients if every previously valid request still succeeds with equivalent semantics, and every response remains within what tolerant clients accept. Formally, if $R_{\text{old}}$ is the set of requests old clients send and $A_{\text{new}}$ the set the new server accepts, compatibility requires $R_{\text{old}}\subseteq A_{\text{new}}$; tightening validation shrinks $A_{\text{new}}$ and can violate inclusion even though the schema diff looks small. The cost of supporting $v$ versions grows combinatorially when versions interact with client platforms and feature flags: test matrix size is roughly $v \times p \times f$, which is why version count must be governed, not just version mechanics. Deprecation economics follow client migration rates: if remaining old-version volume decays exponentially, $V(t)=V_0 e^{-kt}$, the time to reach a removal threshold $\epsilon$ is $\ln(V_0/\epsilon)/k$, and brownouts exist to raise $k$ by surfacing hidden dependencies before removal.

$$R_{\text{old}}\subseteq A_{\text{new}} \qquad T_{\text{sunset}}=\frac{\ln(V_0/\epsilon)}{k}$$

Semantic versioning labels do not enforce any of this; only contract tests, schema-diff tooling in CI, and production telemetry per client version verify inclusion empirically.

**Second example (hypothetical).** A logistics API's v2 still carries 8 million calls per day after v3 launches, decaying at 12% per month as integrators migrate, so $k\approx0.128$ per month. Reaching a removal threshold of 8,000 calls per day, a factor of 1,000 reduction, takes $\ln(1000)/0.128\approx54$ months without intervention, far beyond the planned 18-month sunset. Sensitivity check: if migration rate doubles to about 24% per month through outreach and brownouts, time to threshold roughly halves to about 27 months; if the threshold is relaxed tenfold to 80,000 calls per day with those clients moved to a paid legacy tier, time falls to about 36 months at the original rate. The arithmetic shows sunsets are negotiated with telemetry and incentives, not announced into existence.

**Edge cases beyond the usual list.** Adding an enum value is additive in schema but breaking for clients with exhaustive switch statements that throw on unknown values. Changing default pagination size alters client behaviour without any field changing. Error message text that clients regex-match becomes a de facto contract. Timezone or rounding changes in serialised values pass schema checks while corrupting reconciliation. A new required header added for security breaks old clients as surely as a renamed field. Version negotiation via content type can be stripped by intermediaries, silently downgrading clients. SDK code generation from a changed schema can rename methods, breaking source compatibility even when the wire format is stable.

**Decision rules.** If a change shrinks the accepted request set or alters semantics, then version it because inclusion, not diff size, defines breaking. If clients are mobile or external and cannot upgrade in lockstep, then budget years of overlap because decay rates, not launch dates, set removal time. If telemetry cannot attribute traffic to client versions, then build that first because deprecation without measurement is guesswork. If a field must change meaning, then add a new field and deprecate the old because reused names hide breaking changes from tooling. If internal services deploy together, then prefer additive evolution with contract tests over formal versions because version overhead buys independence you do not need. If old-version volume plateaus, then use brownouts and direct outreach because passive decay will not reach the threshold.

### Sources
- [RFC 8594: The Sunset HTTP Header Field](https://www.rfc-editor.org/rfc/rfc8594.html)
- [Protocol Buffers: Proto3 Language Guide](https://protobuf.dev/programming-guides/proto3/)

## Cheat sheet
- Additive = compatible; remove/rename/retype/tighten/semantic change = breaking, needs version.
- Tolerant readers: clients ignore unknown fields and enum values; contract tests enforce.
- Version via URL/header/date; one implementation + edge translation, not parallel stacks.
- Deprecate with telemetry, Sunset headers, outreach, brownouts; remove below measured threshold.
- Expand-contract for data; error contracts and semantics are part of the API.
