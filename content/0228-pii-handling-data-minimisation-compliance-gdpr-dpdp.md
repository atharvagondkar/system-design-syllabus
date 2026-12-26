---
title: PII handling, data minimisation, compliance (GDPR/DPDP)
group: 11 · Security & privacy
order: 228
---
# PII handling, data minimisation, compliance (GDPR/DPDP)

## Definition

PII handling governs how personally identifiable information — names, contact details, identifiers, location, financial and health data — is collected, stored, used, shared, retained, and deleted under privacy law such as the GDPR in Europe and India's DPDP Act. Data minimisation is the core engineering principle: collect only what a defined purpose requires, keep it only as long as that purpose lasts, and restrict access to those who need it. Compliance is an architecture property — data inventories, purpose binding, consent records, deletion pipelines — not a policy document beside an unchanged system.

## Intuition

Every PII field stored is liability held on behalf of users: breach exposure, regulatory duty, and deletion obligation, compounding across copies in backups, logs, warehouses, and vendor systems. Minimisation is therefore risk reduction with a business case, not bureaucratic restraint. The design question for each field is brutal and simple: what breaks if we never collect this, or delete it after thirty days? Surprisingly often, nothing — and that nothing is the safest data to hold.

## Diagram

```
[Collect minimum PII] --> [Purpose + retention] --> [Delete on schedule]
        |  rights: access, correction, erasure (GDPR / DPDP)
        +--> [Pseudonymise analytics copies]
```

## How it works / Formal theory

Start with a data inventory: what PII exists, where it flows, which purpose justifies it, retention period, and which processors touch it — records of processing under GDPR Article 30, mirrored in DPDP accountability duties. Lawful basis per purpose (consent, contract, legitimate interests) binds usage: data collected for delivery cannot silently train models or feed marketing without a basis. Consent, where relied on, must be specific, informed, and withdrawable as easily as given, with records proving it.

Engineering controls implement the principles: pseudonymisation and tokenisation separating identifiers from behavioural data, encryption with per-tenant or per-user keys enabling crypto-shredding, access control with purpose-based permissions and audit logs, and retention automation that deletes or anonymises on schedule rather than by memory. Data subject rights — access, correction, erasure, portability — need pipelines that find a person's data across primary stores, warehouses, search indexes, and backups, within statutory clocks (GDPR: one month; DPDP: prescribed timelines with breach notification duties).

```
minimisation test per field: purpose? retention? who accesses? what if absent?
erasure: delete/tokenise across primary + warehouse + index + backups (crypto-shred)
breach duties: GDPR notify authority ≤72 h; DPDP notify board + affected users
```

Privacy by design embeds this in development: DPIAs for high-risk processing, default-private settings, synthetic or masked data in non-production, and vendor contracts (DPAs) bounding subprocessors. Cross-border transfer rules constrain region choices, linking privacy architecture to multi-region design. Penalties scale with global turnover under GDPR and per-breach schedules under DPDP, which concentrates executive attention wonderfully.

## Worked example

Hypothetical: a consumer app audits its data and finds precise location retained indefinitely 'for analytics', phone numbers copied into a warehouse without retention, and support tickets containing ID documents in a shared drive. Remediation: location coarsened to city level after 30 days and precise points deleted, warehouse PII tokenised with 13-month retention, ID documents moved to access-controlled storage with 90-day deletion, and an erasure pipeline built that propagates across all three plus backups via per-user key deletion. A subsequent data-subject erasure request completes in four days with an audit trail. The breach that later hits the analytics warehouse exposes tokens, not people — minimisation paid out exactly as designed.

Privacy engineering metrics make the programme manageable: percentage of data stores inventoried and classified, retention policies automated versus manual, erasure request completion time, consent-record coverage, and vendor subprocessor reviews current. Data-protection impact assessments should trigger on new purposes and technologies — ML training on user data, precise location features, biometric anything — early enough to change design. Training engineers on handling PII in logs, tickets, and screenshots prevents the casual copies that audits and breaches so often find.

## Comparisons & trade-offs

| Option | Strengths | Costs / when it loses |
|---|---|---|
| Data minimisation + retention automation | Less liability held; breach impact shrinks; rights easier | Product teams must justify fields; analytics loses hoarded data |
| Pseudonymisation/tokenisation | Behavioural analysis without direct identifiers | Re-identification risk if keys/tokens mishandled; join complexity |
| Per-user encryption + crypto-shredding | Erasure across backups by key deletion | Key management at user scale; search limitations |
| Collect everything, govern by policy | Maximum future optionality for data use | Maximum breach/regulatory exposure; erasure nearly impossible |

## Failure modes & traps

- PII copied into logs, warehouses, and support tools outside the inventory, invisible to retention and erasure pipelines.
- Consent bundled and irrevocable in practice, failing GDPR/DPDP validity and user trust together.
- Production PII in development and test environments with weaker access control.
- Erasure implemented in the primary database only, leaving warehouse, index, and backup copies intact.
- Purpose creep: service data silently reused for marketing or model training without lawful basis.
- No breach notification runbook, missing the 72-hour GDPR clock while debating internally.

## Interview follow-ups

**Q1. What is data minimisation in practice?** Per-field justification by purpose, shortest viable retention, restricted access, and deletion automation — collecting and keeping less by design.

**Q2. How does erasure reach backups?** Crypto-shredding via per-user/tenant key deletion, or documented restore-time suppression lists; pretending backups do not count fails audits.

**Q3. GDPR vs DPDP headline differences?** GDPR: lawful bases, DPIAs, 72-hour breach notice, turnover-based fines. DPDP: consent-centric, data fiduciary duties, board notification, scheduled penalties — architecture largely overlaps.

**Q4. Why tokenise analytics data?** Analysis proceeds on pseudonymous data while direct identifiers stay in a controlled vault, shrinking breach and access scope.

## Cheat sheet

- Inventory first: what PII, where, purpose, retention, processors.
- Minimise per field; automate retention deletion; default private.
- Tokenise/pseudonymise analytics; per-user keys enable crypto-shredding.
- Rights pipelines (access/erasure/portability) span warehouse/index/backups.
- GDPR breach notice ≤72 h; DPDP notify board + users; rehearse the runbook.
