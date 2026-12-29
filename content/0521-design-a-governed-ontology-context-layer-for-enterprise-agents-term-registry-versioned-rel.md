---
title: 'Design a governed ontology/context layer for enterprise agents: term registry, versioned releases, change-notification fan-out, permission inheritance and MCP/API serving (AWS/GCP/Azure)'
group: 17 · Latest AI systems design
order: 521
---
# Design a governed ontology/context layer for enterprise agents: term registry, versioned releases, change-notification fan-out, permission inheritance and MCP/API serving (AWS/GCP/Azure)

> 17.10 AI analytics & semantic serving

## Definition

A governed ontology/context layer is the shared semantic infrastructure between enterprise data and enterprise agents: a term and relationship registry (concepts, typed relationships, rules), versioned releases with deprecate-never-delete, change notification to agent consumers, permission inheritance from source systems, and serving interfaces — MCP tools, APIs, or a semantic service — through which agents resolve meaning instead of guessing column semantics. It composes all five seed pillars into one system: certified concepts, typed relationships with cardinality, SHACL/OWL rules enforced in CI, instances mapped from CRM/ERP/documents with lineage, and governance with versioning and consumer notification. It is distinct from a metrics semantic layer (how a number is calculated) and from a vector index (what text is similar): this layer decides what things mean, who may see and do what, and what evidence an answer rests on.

> Evidence note: built from the public seed post paraphrased 2026-12-29 and primary W3C sources. Cloud service names are architecture mappings to verify against current provider documentation before building; parity across clouds is not asserted. Worked examples are hypothetical and labelled.

## Intuition

Without this layer, every agent team re-derives meaning privately: three agents, three definitions of customer, three answers to the same executive question, none auditable. The design problem is a control plane for meaning with a data plane for instances. The control plane changes slowly and deliberately — term proposals, owner review, validation, versioned release, notification fan-out — while the data plane streams instances that must conform to the pinned release. Serving is where the trade-offs bite: putting the whole ontology in every prompt is stale and token-hungry; exposing it as tools lets agents retrieve the slice they need; hiding it behind a semantic service (intent in, validated query out) maximises control and traceability at the cost of flexibility. Permissions are not an add-on: an agent must inherit the asker's access, so the layer filters terms, instances and actions by identity on every request.

## How it works / Formal framework

- **Registry and release pipeline.** Terms, relationships, shapes and mappings live in version control. A change flows proposal → owner review → CI (reasoner consistency, SHACL fixtures, competency-question tests) → versioned release artefact with changelog → registry publication. Deprecated terms remain resolvable forever with replacement pointers.
- **Notification fan-out.** Releases emit events (term deprecated, definition changed, new major version) to subscribed agents, dashboards and pipelines, with migration windows and usage telemetry tracking who still cites the old version. Agents pin the ontology version they were evaluated against.
- **Serving patterns, chosen per consumer.** In-context for small stable vocabularies; ontology-as-tool (MCP/API retrieval of term definitions, relationships and shapes) for general agents; semantic service for high-stakes questions, where the service compiles intent to a validated query and refuses when no certified term matches. Typed, permissioned actions are the only write path — agents never invent raw SQL or API writes.
- **Permission inheritance.** Identity propagates from user through agent to the layer; term visibility, instance filtering and action authorisation are evaluated per request, and every answer logs term versions, facts and rules used.
- **Instance plane.** Mappings from CRM/ERP/documents populate instances under the pinned release, entity resolution merges duplicates reversibly, SHACL gates quarantine violations, and per-fact lineage (PROV-O) makes answers traceable.
- **Portability and exit.** The registry exports open standards (SKOS, OWL, SHACL, R2RML) even if a vendor product hosts it. A proprietary object model with no export is a lock-in decision and should be priced as one.

The quantitative spine is:

$$\text{trustworthy answer}\iff \text{certified term version}\land\text{conforming instances}\land\text{authorised identity}\land\text{lineage}$$

Remove any conjunct and the answer may still sound right; it is no longer governable. Freshness and cost are budgeted per serving pattern: tool retrieval adds latency, semantic-service compilation adds a hop, in-context adds tokens.

## Diagram

```text
Control plane (slow, governed)
  Proposal -> owner review -> CI gates -> versioned release
                                              |
                              registry + change events
                                              |
Data plane (fast, conforming)                 v
  CRM/ERP/docs -> mappings -> ER -> SHACL gate -> instances
                                              |
Serving: MCP tools / API / semantic service --+
  identity-filtered, version-pinned, lineage-logged
                                              |
                                           Agents
```

## Worked example

Hypothetical worked example (illustrative only). A manufacturer runs, hypothetically, 40 agents across sales, support and finance. Before the layer, "customer" means billing account to finance, ship-to site to support, and CRM account to sales. The design certifies the three concepts separately, maps each source onto them, and serves definitions via MCP tools with version pinning. A later major release splits *Customer* into *AccountHolder* and *Shopper*; deprecation events reach all 40 agents, telemetry shows citations of the old term falling over a ninety-day window, and two stragglers are pinned-and-warned rather than broken. Hypothetical operating numbers: term-resolution p95 latency 120 ms via cached registry reads, refusal-plus-clarification on 7% of questions (genuine ambiguity, logged as backlog), and zero answers citing deprecated terms after window close. Numbers are illustrative; the control/data-plane split, notification contract and identity filtering are the design.

## Deployment — AWS / GCP / Azure

- **AWS:** registry artefacts in versioned object storage with a catalog (Glue Data Catalog / Lake Formation for governed tables and permissions), graph/instance store on Amazon Neptune (RDF/SPARQL and property-graph options — verify current engine support), change events via EventBridge to agent consumers, MCP/API serving behind API Gateway with IAM-based identity propagation, CI gates in the build pipeline. Verify Neptune RDF, catalog and permission-inheritance details against current AWS documentation.
- **GCP:** catalog and governance via Dataplex, warehouse semantic views in BigQuery where metrics dominate, graph traversal options such as Spanner Graph or a dedicated graph store (verify RDF/SPARQL support — do not assume triplestore parity), change events via Pub/Sub, serving via Cloud Run / API Gateway with IAM identity propagation. Verify per-service ontology, lineage and permission features before committing.
- **Azure:** governance and cataloguing via Microsoft Purview, graph data via Cosmos DB (Gremlin API — property graph, not RDF; plan the mapping explicitly), events via Event Grid, serving via API Management with Entra ID identity propagation, fabric/warehouse semantic models where they already exist. Verify Purview lineage scope and Cosmos query semantics against current Azure documentation.

Across all three, the portable core — SKOS/OWL/SHACL artefacts, mappings, CQ tests, release events — stays in version control and open formats; cloud services host it, they do not define it.

## Comparisons & trade-offs

| Approach | Strength | Weakness | When it wins |
|---|---|---|---|
| Governed ontology layer (this design) | Shared meaning, notification, audit, refusal | Platform team and governance to fund | Many agents, consequential answers |
| Metrics semantic layer only | Certified calculations, fast BI | Concept/entity mismatch untouched | Settled concepts, number questions |
| Per-agent prompt glossaries | No platform work | Drift, staleness, unauditable divergence | One agent, low stakes, short life |
| Proprietary object/action platform | Integrated read+write model, tooling | Exit cost; export quality varies | When actions dominate and lock-in is priced in |

This page builds on existing semantic-serving, BI-copilot and agent-fleet lessons; its addition is concept/relationship governance as a system — registry, release, notify, pin — with agent-facing semantic contracts.

## Failure modes & traps

- Building the registry but no notification or pinning, so releases silently change agent behaviour.
- Serving the whole ontology in-context: token cost, staleness and no access filtering.
- Permission checks at login only, while instances and actions need per-request identity filtering.
- No refusal path in the semantic service, so unmatched questions get nearest-column guesses.
- Proprietary-only storage with no open-standards export; exit becomes a re-modelling project.
- Assuming cloud parity for RDF/SPARQL, lineage and catalog features without verifying each provider.

## Interview follow-ups

**1. Ontology in prompt, as tool, or behind a service?**
In-context for tiny stable vocabularies; as-tool for general retrieval with version pinning; behind a semantic service when refusal, validation and audit matter most. Cost, staleness and control decide per consumer.

**2. How do 40 agents survive a breaking term change?**
Major release, deprecate-never-delete, machine-readable notification, migration window, usage telemetry, pinned-and-warned stragglers. Nobody upgrades by surprise.

**3. Where do permissions live?**
Identity propagates user → agent → layer; term visibility, instance filters and action authorisation evaluate per request and log with the answer's lineage.

**4. How is this different from a semantic layer?**
Semantic layers certify calculations; the ontology layer certifies concepts, relationships, identity and permitted actions. Precise numbers over mismatched entities are still wrong.

**5. What is your exit plan from a vendor ontology product?**
Open-standards export (SKOS/OWL/SHACL/mappings) tested regularly, registry artefacts in version control, and CQ tests that run outside the vendor runtime.

## Mastery check

- Draw the control/data-plane split with release, notification and pinning flows.
- Choose a serving pattern per consumer and defend cost, staleness and control.
- Map the design onto AWS, GCP and Azure without asserting unverified parity.
- Specify refusal, permission inheritance and lineage logging for one agent answer end to end.

## Sources

- Anurag Karuparti, 2026-12-28, seed post: the 5 pillars that turn messy enterprise data into something AI agents can trust — https://lnkd.in/p/dJn2Z-2v (author framing; paraphrased, claims unverified)
- W3C, OWL 2 Web Ontology Language Structural Specification, W3C Recommendation 11 December 2012 — https://www.w3.org/TR/owl-syntax/
- W3C, Shapes Constraint Language (SHACL), W3C Recommendation 20 July 2017 — https://www.w3.org/TR/shacl/
- W3C, PROV-O: The PROV Ontology, W3C Recommendation 30 April 2013 — https://www.w3.org/TR/prov-o/
