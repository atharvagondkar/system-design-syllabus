---
title: 'Replay-gateway test infrastructure at scale: content-addressed cassette store, no-upstream CI execution and tenant isolation on AWS, GCP and Azure'
group: 17 · Latest AI systems design
order: 531
---

# Replay-gateway test infrastructure at scale: content-addressed cassette store, no-upstream CI execution and tenant isolation on AWS, GCP and Azure

> Agent test cassettes · System Design

## Definition

Replay-gateway test infrastructure is the shared platform form of record/replay cassettes: a gateway or sidecar interception point in front of model and tool calls, a content-addressed cassette store keyed by canonical-request SHA256 with a metadata index, CI runners whose egress denial proves no upstream call can occur, a redaction pipeline that runs before anything is stored, per-tenant and per-repo isolation with retention, and a re-record service with approval workflow and diff artefacts. 
> Evidence note: seed post by Bernard Tavares, 2026-12-28 (strict-miss `CassetteMissError`, canonical-request SHA256, record wraps retries/circuit breaker, replay with no upstream, cache-on-miss rejected); creator claims are author-claimed/unverified. Hypothetical numbers are labelled; verify current cloud service specifics before relying on them.

## Boundary — what this is not

This is deterministic test infrastructure, not an eval platform. It differs from 0485 Eval platform trace replay at scale, which re-executes candidate configurations against recorded production traces and scores them with the model in the loop; cassette replay grades nothing and removes the model so deterministic code runs offline. It differs from 0388 Regression gates in CI, which decide pass/fail thresholds for prompts, models and harness changes; this platform supplies the recorded responses and the no-upstream execution those gates may consume. It is also not mocking (hand-written assumptions) and not a response cache: a store miss in CI fails closed, never falls through to the live model.

## Intuition

Fifty teams' cassettes are a data platform holding prompts, tool results and potentially PII, with different owners, blessing rights and retention duties. Content addressing deduplicates shared system prompts, tool schemas and responses, so growth tracks distinct behaviour, not test count. Egress denial turns "CI does not call the model" into an auditable network fact, and the re-record service turns behaviour change into a reviewed artefact instead of a cache side effect.

## How it works / Formal framework

- **Interception point.** Gateway library or sidecar implementing the model/tool interface in two modes. Record wraps the real stack including retries and circuit breaker; replay is an implementation with no upstream object, resolving canonical-request hashes against the store. Strict miss returns a named error with cassette and hash; there is no fall-through path in the replay binary or its network policy.
- **Content-addressed store.** Objects keyed by SHA256 of canonical request (and response blobs keyed by their own hash), so shared prefixes — system prompts, tool definitions, common responses — deduplicate across cassettes and tenants where policy allows. Reference counting from cassette manifests; garbage collection of orphaned objects after retention; immutable objects, new versions are new hashes.
- **Metadata index.** Cassette id, owner, repo, tenant, model snapshot, canonicalisation and schema versions, recorded-at, last-used, expiry, blessing history. Queries that matter: stale cassettes by age/snapshot, unused cassettes, churn by team, cassettes containing a given tool or prompt fragment during incident response.
- **No-upstream proof.** CI runners in a network segment with egress denied to model/tool endpoints and DNS, a canary endpoint that alarms if contacted, and an audit log of attempted egress. Zero CI token spend is the financial shadow of the same proof. Store outage fails closed: tests error, they never degrade to live calls.
- **Redaction pipeline.** Before storage: auth/header stripping, secret scanning, PII detection on prompts and tool results, quarantine queue for flagged cassettes with owner review. Nothing enters the content-addressed store unredacted, because content addressing makes later scrubbing a re-keying exercise and git-style history retains leaks.
- **Tenant isolation.** Namespaces per tenant/repo, encryption keys per tenant, access audit on every read, sharing only by explicit grant of specific cassette manifests. Cross-tenant dedup is an optimisation that must not become a side channel: existence of a hash must not leak another tenant's prompt.
- **Re-record service.** Explicit request naming cassettes and reason, execution in a controlled environment with live access, grouped diff artefact (request changes, response changes, tool-choice flips), approval by cassette owners, atomic manifest swap, rollback to prior manifest. Bulk re-record without per-cassette diffs is rejected by the service, not by policy documents.
- **Staleness and drift.** Expiry sweeps by age and model-snapshot retirement; scheduled live-drift jobs comparing fresh answers with recorded expectations, reported separately from cassette-green so nobody reads replay as live assurance.

$$ \text{stored bytes} \approx \sum_{\text{distinct objects}} \text{size} \;\ll\; \sum_{\text{cassettes}} \text{size} \quad\text{when prefixes are shared} $$

$$ \text{CI guarantee} = \text{no upstream object} \;\land\; \text{egress denied} \;\land\; \text{fail closed on store outage} $$

## Diagram

```text
RECORD (controlled env, live access, named cassettes)
agent -> gateway recorder -> retries/breaker -> live model/tools
              |
              v
   redaction pipeline -> quarantine? -> content-addressed store
                                          (hash -> object, dedup)
   metadata index: owner, tenant, snapshot, versions, expiry, blessings

REPLAY (CI runners, egress denied, canary armed)
agent -> replay gateway (no upstream) -> hash lookup -> recorded response
              | miss / store down
              v
        fail closed: CassetteMissError (cassette + hash), never live fill

RE-RECORD SERVICE: request -> controlled record -> grouped diff -> approval
                   -> atomic manifest swap -> rollback available
```

## Worked example

Hypothetical numbers, labelled as such: 500 cassettes, mean logical size 180 KB, would be 90 MB naively. Shared system prompts and tool schemas deduplicate at a hypothetical 55% ratio, so stored objects total about 40 MB, growing a hypothetical 3 MB per month at current churn. A model-snapshot retirement invalidates 212 cassettes as a class via the metadata index; the re-record service produces one grouped diff in which 17 tool-choice flips are reviewed before the manifest swap. During the same month, egress logs show zero attempted model calls from CI and CI token spend is exactly zero. Numbers invented; dedup, invalidation-by-index and proof-by-egress are the lessons.

## Comparisons & trade-offs

| Design choice | Wins when | Loses when |
| --- | --- | --- |
| Content-addressed shared store | Many teams, shared prefixes, audit needs | Isolation/side-channel design is real work |
| Cassettes committed per repo | Small suite, simple review in PRs | Dedup, staleness sweeps and access control do not scale |
| Sidecar interception | Polyglot fleets, uniform policy | Extra hop, versioning across languages |
| Library interception | Typed gateway interface, lowest latency | Every stack reimplements miss/redaction semantics |
| Fail-closed on store outage | Green always means replayed | Store availability becomes CI availability |

## Traps

- Cache-on-miss fall-through anywhere in the platform: one convenience path destroys the guarantee and the audit story.
- Cross-tenant dedup leaking prompt existence through hash-presence probing.
- Storing first, redacting later: content addressing plus history makes leaks permanent.
- Re-record service that approves in bulk; blessing must stay per-cassette-diff reviewable.
- Reporting cassette-green beside eval scores without labels, recreating false confidence at platform scale.

## Deployment — AWS / GCP / Azure

- **AWS:** S3 for content-addressed objects with versioning and Object Lock where retention requires it, DynamoDB metadata index, ECS/Fargate or CodeBuild CI runners in VPC subnets with egress denied by security group/NACL and DNS firewall rules, KMS keys per tenant, CloudTrail audit. Verify specifics.
- **GCP:** Cloud Storage objects, Firestore metadata index, Cloud Build or Cloud Run jobs with VPC egress controls/VPC-SC perimeters, Cloud KMS per tenant, Cloud Audit Logs. Verify specifics.
- **Azure:** Blob Storage objects, Cosmos DB metadata index, Container Apps or Azure Pipelines agents with NSG/Azure Firewall egress denial, Key Vault keys per tenant, Azure Monitor audit. Verify specifics.


## Follow-ups

**1. Store outage during a release freeze?** Fail closed and say so; a local read-only replica of manifests/objects in the CI account raises availability without weakening the no-upstream guarantee. Never fall through to live.

**2. How is tenant isolation tested?** Negative tests: cross-tenant manifest read denied, hash-existence probe returns indistinguishable responses, key rotation per tenant, audit log completeness checks.

**3. Cassette contains PII discovered months later?** Quarantine the manifest, rotate any secret, re-record redacted replacements, purge objects under retention/legal process, and treat prior reads from the audit log as the exposure list.

**4. Sizing?** Objects scale with distinct behaviour, index rows with cassettes and blessings; the scarce resource is reviewer attention, which the diff artefact must ration.

**5. Multi-region CI?** Read replicas of objects/manifests per region, single-writer re-record service, manifest swap as the consistency point; replay reads are hash lookups and tolerate replica lag by failing closed on missing objects.

## Mastery check

You can draw the platform with record, replay and re-record paths separated; state the fail-closed and no-upstream guarantees and how each is proved; size storage with dedup maths; design tenant isolation including the hash-existence side channel; and map every component to AWS, GCP and Azure primitives while keeping the invariant identical across clouds.

## Sources

- Bernard Tavares, 2026-12-28 — https://lnkd.in/p/d-EDp_pN (seed; author claims unverified)
- Victor Ndunda, AgentReplay deterministic replay (author-claimed) — https://www.linkedin.com/posts/victorndunda10_agentreplay-deterministic-replay-and-counterfactual-activity-7482113230765506560-l3FO
- RFC 8785, JSON Canonicalization Scheme (IETF, June 2020)
- Anthropic, Demystifying evals for AI agents (Jan 2026) — https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents
