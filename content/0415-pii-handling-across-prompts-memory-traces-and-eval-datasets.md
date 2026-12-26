---
title: PII handling across prompts, memory, traces and eval datasets
group: 17 · Latest AI systems design
order: 415
---
# PII handling across prompts, memory, traces and eval datasets

## Definition
PII handling in AI systems is the lifecycle discipline for personally identifiable information as it flows through prompts, retrieved context, agent memory, traces/logs, eval datasets and fine-tuning data: minimisation, lawful basis and consent, redaction/tokenisation, access control, retention and deletion, and breach readiness. AI systems multiply PII copies — every trace, dataset and memory store is another database of personal data with its own risk.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| PII in prompt      |     | memory/trace/eval  |     | redact + retain    |
|                    | --> | stores             | --> | policy             |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- deletion ----+
```

## Intuition
A prompt containing a customer's details does not stay in the prompt. It lands in provider logs, your traces, judge-grading payloads, eval cases mined from failures, annotation queues and long-term memory. Each copy needs a purpose, a retention limit and a deletion path, or the organisation accumulates unmapped personal-data sprawl that privacy law and breach impact will eventually price.

## How it works / Formal theory
Data-flow mapping first: enumerate where PII enters (user input, retrieval, tools, memory), where it is processed (model provider — check retention/training terms and region), and where it persists (traces, datasets, annotations, backups, vector stores). Classify sensitivity (identifiers, financial, health, location, credentials) and apply handling tiers.

Controls by stage: input — detect and redact/tokenise PII before model calls where the task allows (replace names/account numbers with placeholders, rehydrate in output); retrieval — ACL-filtered search so users only retrieve their own data, chunk-level permissions; memory — explicit consent for long-term memory, user-visible/editable memories, expiry; traces — redaction before storage, tiered retention, restricted access, audit; eval datasets — scrubbed cases, synthetic substitutes where possible, provenance and deletion propagation; annotation — minimised exposure, vendor terms, secure tooling.

Rights and compliance mechanics: deletion requests must find PII across traces, datasets, memories and vector stores (pseudonymous subject keys enable this); data-residency constraints on model providers and trace storage; purpose limitation (support transcripts reused for training need a basis); provider contracts covering retention, sub-processors and training use. Embeddings are not anonymisation: vectors can leak source content and remain personal data.

```
PII copies = prompts + provider logs + traces + judge payloads + eval sets + memory + backups
each copy needs: purpose + owner + retention + deletion path + access control
```

Detection quality: pattern detectors for structured identifiers, NER models for names/addresses, measured recall on labelled samples; redaction failures are expected, so layer with access control and retention limits.

## Worked example
Hypothetical: a healthcare-adjacent support agent. Mapping finds patient details in prompts, traces (30-day retention), judge payloads to a third-party model, and 1,200 eval cases mined from real conversations. Remediation: input redaction tokenises names, dates and record numbers before model calls (task quality unchanged on evals, since reasoning rarely needs true identifiers); judge grading moves to a contracted zero-retention endpoint with redacted payloads; eval cases are scrubbed and 300 replaced with synthetic equivalents; trace payload retention cut to 7 days with role-based access; memory features require explicit opt-in with a user-facing memory manager. A deletion drill verifies one subject's data is removed from traces, datasets, memory and vector store within policy time. Residual risk documented: free-text clinical details that redaction misses, mitigated by access control and short retention.

Vendor management is a PII control: model, judge, annotation and observability providers each receive personal data, so contracts must cover purpose, retention, training use, sub-processors, region and deletion — verified, not assumed from marketing pages. Maintain a register of which provider sees which data classes, and re-check terms on renewal, since provider defaults change. Where terms cannot meet requirements, redaction or self-hosting must close the gap technically.

## Comparisons & trade-offs
| Control | Protection | Quality/UX cost | Limits |
|---|---|---|---|
| Input redaction/tokenisation | Strong, upstream | Possible context loss | Detector recall |
| Provider zero-retention terms | Contractual | Vendor choice limits | Your own copies remain |
| Trace redaction + short retention | Breach impact cut | Debugging harder | Derived datasets |
| Synthetic eval data | Removes real PII | Realism gap | Generation quality |
| ACL-filtered retrieval | Prevents cross-user leaks | Index complexity | Permission sync lag |
| Memory consent + controls | User trust, compliance | Feature friction | Stored memory still sensitive |

## Failure modes & traps
- Eval datasets and annotation queues exempted from privacy controls, becoming permanent PII archives.
- Assuming embeddings or hashed ids are anonymous.
- Provider terms unexamined: prompts retained or used for training by default.
- Long-term memory storing sensitive disclosures users never agreed to persist.
- Redaction measured by precision while recall failures leak identifiers at volume.
- Deletion requests impossible because copies were never mapped.

## Interview follow-ups
**Q: Where does PII accumulate in an AI feature?** A: Prompts, provider logs, traces, judge payloads, eval/annotation sets, memory, vector stores, backups — map every copy.
**Q: Redact before model call or after?** A: Before, where task allows, with tokenisation/rehydration; measure quality impact on evals.
**Q: Eval data privacy?** A: Scrub real cases, prefer synthetic, provenance + deletion propagation, restricted access.
**Q: Memory design?** A: Opt-in, visible/editable, expiring, sensitivity-filtered; never silently persist sensitive disclosures.
**Q: Deletion request execution?** A: Pseudonymous subject keys across stores, propagation to derived data and backups per policy, audit trail.

## Cheat sheet
- Map every PII copy; each needs purpose, retention, access control, deletion path.
- Tokenise/redact upstream; check provider retention/training/region terms.
- Traces and eval sets are personal-data stores — redact, tier, restrict.
- Embeddings are not anonymisation; ACL-filter retrieval.
- Memory: consent, visibility, expiry. Drill deletion end-to-end.
