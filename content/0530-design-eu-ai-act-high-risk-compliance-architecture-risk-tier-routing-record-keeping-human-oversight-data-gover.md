---
title: 'Design EU AI Act high-risk compliance architecture: risk-tier routing, record-keeping, human oversight, data governance and conformity evidence (AWS/GCP/Azure)'
group: 17 · Latest AI systems design
order: 530
---

# Design EU AI Act high-risk compliance architecture: risk-tier routing, record-keeping, human oversight, data governance and conformity evidence (AWS/GCP/Azure)

> AI feature marble run · System Design

## Definition

EU AI Act high-risk compliance architecture is the set of system planes that make a regulated AI system operable and auditable: risk-tier classification as a routing input, record-keeping and logging, human oversight with real authority, data-governance lineage, accuracy/robustness monitoring, incident reporting, and a technical-documentation/conformity evidence pipeline versioned against significant design change. Generic policy, residency and audit architecture is necessary but not sufficient: classification under the Act decides which duties apply, to which feature, and from when — and that decision has to live in the system, not in a spreadsheet.

> Evidence note: dates verified against primary sources below (Digital Omnibus, Regulation (EU) 2026/1744). Seed post by Bhavishya Bharadwaj, 2026-12-28, author-claimed/unverified. This is architecture guidance, not legal advice; classification determinations belong with counsel. Hypothetical numbers are labelled.

## The dates, correctly

After the Digital Omnibus, Chapter III high-risk obligations apply from **2 December 2027** for stand-alone **Annex III** systems (Article 6(2): biometrics, critical infrastructure, education, employment, essential services including credit scoring, law enforcement, migration, justice) and from **2 August 2028** for **Annex I** systems embedded in regulated products (Article 6(1)). Earlier duties already apply: prohibitions and AI literacy from 2 Feb 2025, governance and GPAI model obligations from 2 Aug 2025, and general application including **Article 50 transparency** from 2 Aug 2026, with a narrow four-month marking transition for generative systems already on the market. Never say the AI Act starts in Dec 2027: that sentence misplans two years of duties. Grandfathering turns on when a system type/model was first placed on the market and whether a significant design change follows, so versioning is a compliance feature.

## Architecture

```text
Feature registry (per feature: tier, annex, owner, market date,
                  model/prompt versions, significant-change log)
        | classification as routing input
Request -> tier router -> [prohibited: refuse]
                       -> [high-risk Annex III/I: full plane]
                       -> [transparency: Art. 50 disclosure/marking]
                       -> [minimal: standard logging]
Full plane: data-governance lineage -> model service
  -> human-oversight queue (competence, override authority, SLA)
  -> decision + explanation surface
  -> immutable record store (inputs, outputs, versions,
     oversight decisions, overrides) with retention policy
Monitoring: accuracy/robustness by slice, drift, incidents
Evidence pipeline: risk file, eval reports, data sheets,
  change log -> conformity documentation pack (build artefact)
```

**Classification service and registry.** Every feature registers its tier, annex basis, intended purpose, provider/deployer role, first-market date and version lineage. The router reads the registry at request time, so a reclassification changes behaviour without a redeploy, and an unregistered feature defaults to the stricter plane. Scope creep — a support summariser that starts scoring creditworthiness — is caught as a registry change requiring reclassification, not discovered in an audit.

**Record-keeping.** Log inputs, outputs, model and prompt versions, retrieved evidence, oversight decisions and overrides, with tamper-evident append-only storage and a retention policy matched to the duty. The log schema is designed for reconstruction: given a decision ID, you can replay what the system saw, which version decided, who overrode it and why. Personal-data minimisation and GDPR duties apply simultaneously, so log references and hashes where raw payloads are not required, and pin regions accordingly.

**Human oversight.** Oversight is a capacity-planned queue, not a button. Size it: if volume is $N$ decisions/day, flag rate $f$, and handling time $h$ minutes, required reviewer-hours $\approx N f h / 60$ before SLA headroom — hypothetical: $N=20{,}000$, $f=5\%$, $h=4$ gives about 67 reviewer-hours/day, which is a staffing plan, not a UI detail. Reviewers need competence, context and authority to override; monitor override rate and agreement to detect rubber-stamping, and sample auto-approved decisions for audit.

**Data governance.** Lineage for training, validation and test data: provenance, collection basis, quality criteria, bias examination by relevant segment, and versioned datasets tied to model versions. Eval reports are generated per release and stored as evidence, with slice metrics for the groups the annex category puts at risk.

**Transparency plane (Article 50).** Disclosure where users interact with AI, and machine-readable marking of generated content, implemented as serving-layer concerns so every surface inherits them. These duties are already in application; they are not part of the 2027/2028 high-risk delay.

**Conformity evidence as a build artefact.** The risk-management file, technical documentation, eval and robustness reports, logging design, oversight design and change log are assembled by the release pipeline from the registry and record store. A significant design change — new intended purpose, materially different model, expanded population — flags the evidence pack for re-assessment before release. If evidence assembly is manual, it will be stale exactly when a regulator or enterprise customer asks.

## Deployment — AWS / GCP / Azure

- **AWS:** registry and router on ECS/Lambda with DynamoDB or Aurora; immutable record store on S3 Object Lock with KMS and CloudTrail; oversight queue on SQS with a reviewer console; monitoring via CloudWatch and SageMaker Model Monitor; region pinning for residency. Verify specifics.
- **GCP:** Cloud Run services, Firestore/AlloyDB registry, Cloud Storage with retention policies/Bucket Lock for records, Pub/Sub oversight queue, Vertex AI model monitoring, Cloud KMS and audit logs. Verify specifics.
- **Azure:** Container Apps, Cosmos DB/SQL registry, Blob Storage immutable policies for records, Service Bus queue, Azure ML monitoring, Key Vault and Azure Monitor. Verify specifics.

Across clouds the invariants are the same: append-only records, key management with separation of duties, identity-scoped access to the registry and logs, and evidence export that does not depend on one vendor's console.

## Scaling and failure modes

Logging volume scales with decisions, so tier storage (hot index, cold immutable archive) and sample only where the duty permits — never sample the oversight record. The oversight queue is the human bottleneck: backpressure must degrade to narrower automation scope, not silent auto-approval. Registry unavailability defaults strict. Incident reporting needs a severity path from monitoring to a named owner with regulatory clocks in mind. Multi-market deployment routes by jurisdiction as well as tier, because the same feature can be high-risk in the EU and merely transparency-bound elsewhere.

## Compliance plane vs generic audit architecture

| Concern | Generic audit architecture | EU high-risk plane adds |
|---|---|---|
| Classification | Data sensitivity tags | Annex I/III tier per feature as routing input, with application dates |
| Logging | Request/response logs | Decision reconstruction: versions, evidence, oversight, overrides, retention duty |
| Human review | Optional approval step | Capacity-planned oversight with competence, authority, rubber-stamp detection |
| Data | Lineage for debugging | Governance: provenance, quality criteria, bias examination tied to model versions |
| Release | Changelog | Conformity evidence pack; significant-change flagging and grandfathering dates |
| Transparency | Help-centre disclosure | Article 50 interaction disclosure and machine-readable marking in the serving layer |

The practical consequence is sequencing. Classification and registry come first because they decide which plane each feature needs; record-keeping and oversight are long-lead builds with staffing implications; evidence automation pays off at the first enterprise security review or regulatory request. Teams that treat the 2027/2028 dates as start dates will discover that logging schema, oversight capacity and data lineage cannot be retrofitted onto two years of unrecorded decisions — the architecture has to be recording before the duty bites, which is precisely why the earlier transparency and governance duties matter as forcing functions.

## Traps

- Planning to Dec 2027 as if nothing applies before: bans, GPAI and transparency duties are already live, and Annex I is Aug 2028, not Dec 2027.
- One tier for the whole product instead of per feature, so scope creep inherits the wrong plane.
- Oversight as a UI button with no capacity maths, competence requirement or override authority.
- Logs that cannot reconstruct a decision: missing versions, missing oversight record, mutable storage.
- Evidence assembled manually before audits instead of emitted by the release pipeline.

## Follow-ups

1. **Annex III or Annex I?** Stand-alone sensitive-use system vs AI embedded in a regulated product; dates 2 Dec 2027 vs 2 Aug 2028.
2. **What already applies today?** Prohibitions/AI literacy, GPAI/governance, Article 50 transparency.
3. **How big is the oversight team?** Volume × flag rate × handling time, plus SLA headroom and sampling.
4. **What is a significant design change?** Purpose, model, population or performance changes that re-trigger conformity work; version and flag them.
5. **Provider or deployer?** Duties differ; the registry records the role per feature and market.

## Mastery check

Classify three features (credit scoring, hiring screening, support chatbot), draw the registry/router/record/oversight/evidence planes for each, date every duty, and size the oversight queue for one of them with labelled hypothetical numbers.

## Sources

- Regulation (EU) 2026/1744 (Digital Omnibus on AI) — https://eur-lex.europa.eu/legal-content/EN-ES/TXT/?uri=CELEX:32026R1744
- European Commission, AI Act high-risk guidelines — https://digital-strategy.ec.europa.eu/en/policies/guidelines-ai-high-risk-systems
- Council of the EU, 29 June 2026 — https://www.consilium.europa.eu/en/press/press-releases/2026/06/29/artificial-intelligence-council-gives-final-green-light-to-simplify-and-streamline-rules/?trk=feed-detail_main-feed-card_feed-article-content
- Bhavishya Bharadwaj, 2026-12-28 — https://lnkd.in/p/dFNWYjDy (author-claimed/unverified)
