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

## Deep dive — derivations, edge cases and decision rules

### Copy multiplication and detector recall
PII risk scales with copies and retention. If one conversation creates $c$ stored copies each retained $d$ days, exposure is proportional to $c\times d$ record-days. Cutting trace retention from $90$ to $7$ days reduces that store's exposure by $92\%$ even with identical access control. Detector recall compounds similarly: if redaction recall is $98\%$ per identifier and a prompt contains $20$ identifiers, probability all are caught is $0.98^{20}\approx67\%$, so one third of such prompts leak at least one identifier into downstream stores. Reporting precision alone hides this.

$$
P(\text{clean})=R^{n},\qquad
\text{exposure}\propto\sum_{stores}\text{records}\times\text{retention days}
$$

Tokenisation changes the equation only if the mapping vault is separated, access-logged, and excluded from traces and eval exports. A placeholder that is stable across sessions is itself a pseudonymous identifier and can re-link behaviour.

### A second example: retail banking chat
Hypothetical: $80{,}000$ chats/day contain an average of $6$ identifiers. Input redaction recall is $97\%$ per identifier, so $P(\text{clean})=0.97^6\approx83\%$; about $13{,}600$ chats/day still carry at least one identifier into traces. If traces retain $30$ days, the exposed pool approaches $408{,}000$ chats before deletion, ignoring backups. Sensitivity: raising recall to $99.5\%$ makes clean probability $97\%$ and cuts daily leakage to about $2{,}400$ chats, a $5.7\times$ improvement from $2.5$ points of recall. Cutting retention to $3$ days reduces the standing pool another $10\times$ without any detector improvement. If eval mining samples $2\%$ of failed chats into a dataset retained for two years, that small sample becomes the longest-lived copy: $80{,}000\times0.02\times730\approx1.17$ million chat-days of exposure, potentially exceeding the trace store. Synthetic replacement for the highest-sensitivity slices attacks the tail that retention policy misses.

Quality impact must be measured by slice. Redacting account numbers rarely harms intent classification, but redacting names and dates can harm dispute timelines; placeholders preserving type and relative order usually recover most utility.

### Edge cases
Free-text disclosures contain relatives' data, health details, and credentials that pattern detectors miss. Embeddings and nearest-neighbour search can surface memorised text. Annotation vendors may retain screenshots outside the main contract. Backups and warehouse snapshots outlive deletion jobs. Memory features merge facts across contexts, creating sensitive inferences no single prompt contained. Subject keys themselves become targets because they join every store.

### Decision rules
If detector recall per identifier is below $99\%$ for high-sensitivity fields, then combine redaction with short retention and restricted trace access; do not claim anonymisation. If a derived dataset retains data longer than its source, then require explicit approval and scrubbing evidence. If deletion cannot be demonstrated across traces, vectors, memory, and eval sets within policy time, then pause new PII collection features. If placeholders are stable across sessions, then treat them as personal data with vault controls. If synthetic data matches real-data eval conclusions within $2$ points, then prefer synthetic for routine regression sets.

Privacy reviews should sample real traces under controlled access to verify redaction claims, because synthetic tests miss messy human disclosure. Measure detector recall by field type, language, and channel; names in one language or account formats from a new region can collapse recall silently. Data-subject rights need rehearsed workflows with owners and deadlines, including propagation to annotation vendors and model providers. Purpose limitation should be enforced technically where possible: datasets created for support quality should not be queryable for marketing or training without a new approval record. Retention jobs need success metrics and alarms, since a silently failing deletion pipeline creates indefinite storage.

Privacy metrics belong beside quality metrics in release reviews, with recall, retention-job success, deletion-drill duration, and vendor-copy counts reported for every material model, prompt, trace, or dataset change.

Exceptions should expire automatically unless owners renew them with fresh evidence.

### Sources
- [Regulation (EU) 2016/679, General Data Protection Regulation](https://eur-lex.europa.eu/eli/reg/2016/679/oj)
- [NIST Privacy Framework](https://www.nist.gov/privacy-framework)

## Cheat sheet
- Map every PII copy; each needs purpose, retention, access control, deletion path.
- Tokenise/redact upstream; check provider retention/training/region terms.
- Traces and eval sets are personal-data stores — redact, tier, restrict.
- Embeddings are not anonymisation; ACL-filter retrieval.
- Memory: consent, visibility, expiry. Drill deletion end-to-end.
