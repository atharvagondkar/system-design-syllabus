---
title: Payments / ledger family
group: 16 · Case playbooks & pattern recognition
order: 324
---
# Payments / ledger family

## Prompt, objective, constraints
Design a payments/ledger system: accept payments, move money between accounts, guarantee no double-spend, no lost or duplicated transactions, and full auditability. Objective: double-entry accounting, idempotency, consistency under failure, and reconciliation with external providers. Constraints: correctness dominates availability for money movement; every state change must be explainable months later; external rails (cards, bank transfers) are asynchronous and unreliable.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| payment API +      |     | double-entry       |     | settlement /       |
| idempotency        | --> | ledger             | --> | payout             |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- reconciliation breaks ----+
```

## Clarifying questions
Payment types (card, bank transfer, wallet, internal transfers)? Currencies and FX? Scale (TPS, accounts)? Settlement timing and holds/authorisations? Refunds, chargebacks, disputes? Regulatory scope (PCI, KYC/AML, ledger retention)? Availability target during provider outage?

## Structure
API tier with idempotency keys → payment service (state machine: initiated → authorised → captured → settled / failed / refunded) → ledger service (append-only double-entry journal) → provider adapters (card networks, banks) → reconciliation and reporting. Supporting: fraud/risk scoring in path, webhook ingestion with signature verification, outbox pattern for reliable event publication, audit log.

## Quantified model solution
Hypothetical: 5,000 TPS peak payments, 50M accounts. Volume is modest for modern databases; correctness is the hard part. Ledger model: every movement is a journal entry with balanced debit/credit lines summing to zero per currency:

```
transfer $100 A->B:  debit A 100, credit B 100   (Σ lines = 0)
balance(account) = Σ credits - Σ debits   (derived, cached with version)
invariant: no account overdrawn unless explicitly allowed (credit line)
```

Append-only entries, never updates or deletes; corrections are reversing entries. Balances are materialised views updated in the same transaction as the journal insert, with the journal as source of truth for rebuilds. Concurrency: serialise per account (row lock / single-writer partition by account ID) to prevent double-spend; cross-account transfers lock in deterministic order to avoid deadlock, or use a two-phase hold/capture model. Idempotency: client-supplied key stored with request hash and response; retries return the original result — essential because timeouts are ambiguous. Provider interaction: authorise/capture state machine persisted before calling out; webhooks verified, deduplicated by event ID, applied idempotently; nightly reconciliation compares ledger vs provider settlement files and queues breaks for investigation. Money representation: integer minor units, explicit currency, no floats.

Throughput check: 5k TPS × ~4 ledger lines = 20k inserts/s — one strong relational primary with partitioning by account hash for growth; sharding complicates cross-shard transfers, so shard late and by account locality.

Risk and compliance run inside the payment path: fraud scoring before authorisation, sanctions/AML screening on parties, velocity limits per account and instrument, and step-up authentication for anomalous transactions. Holds and authorisations model money that is reserved but not settled — card auths, marketplace escrow, hotel deposits — as explicit ledger states with expiry, not as balance hacks. Fees, taxes, and FX conversions are their own journal lines so revenue reporting reconciles to the same source of truth. Operationally, the ledger demands change control, dual approval for manual adjustments, and immutable audit of who touched what; finance sign-off on reconciliation breaks is a designed workflow, not an email thread.

## Comparisons & trade-offs
| Choice | Wins when | Loses when |
|---|---|---|
| Double-entry ledger | auditability, invariants | implementation discipline |
| Mutable balance column only | simplicity | no audit, race-prone, unrecoverable errors |
| Synchronous provider call | immediate answer | coupling to provider latency/outage |
| Async state machine + webhooks | resilience, rails reality | complexity, eventual UX states |
| Single relational primary | atomicity, simplicity | write ceiling, regional latency |
| Sharded by account | scale-out | cross-shard transfer coordination |
| Event-sourced ledger | replay, derived views | operational maturity required |

## Scaling and cloud mapping
Partition by account when needed; keep journal in append-optimised storage with PITR backups; read replicas for statements/reporting. AWS: Aurora PostgreSQL, SQS/EventBridge outbox, KMS for keys, S3 for settlement files. GCP: Cloud SQL/Spanner (strong consistency, multi-region), Pub/Sub, Cloud KMS. Azure: Azure SQL/Cosmos DB with strong consistency, Service Bus, Key Vault. PCI scope minimised by provider-hosted card fields/tokenisation so card numbers never touch your servers. Multi-region: active-passive for ledger writes per account home region; active-active money movement demands consensus and is rarely worth it.

## Failure modes & traps
Double-charge on client retry without idempotency keys. Float arithmetic rounding money. Updating balances without journal entries, destroying audit. Webhook applied twice or out of order corrupting state. Assuming provider success/failure from a timeout instead of querying status. Reconciliation skipped until finance finds breaks months later. Negative-balance race from concurrent debits checking balance outside the lock/transaction.

## Interview follow-ups
**Q: Payment timed out — charged or not?** A: Idempotency key + status query to provider; state machine reconciles to a terminal state, client sees pending meanwhile.
**Q: Refund after settlement?** A: New reversing journal entry linked to original; provider refund API; balance effects follow entry rules.
**Q: Hot account (marketplace escrow)?** A: Sub-accounts/sharded counters with periodic netting; serialisation point designed explicitly.
**Q: Exactly-once across services?** A: Outbox + idempotent consumers; atomicity inside the ledger DB, at-least-once outside.
**Q: Audit a balance from last year?** A: Replay journal entries to that timestamp; materialised balance is a cache, journal is truth.

## Rubric & closing
Strong answers lead with double-entry invariants, idempotency, integer money, state machines, and reconciliation — not scale theatre. Closing: "Every movement is a balanced, append-only journal entry; balances are derived and cached under per-account serialisation. Idempotency keys make retries safe, provider interactions run as persisted state machines reconciled nightly, and corrections are reversing entries, never edits. The system scales by account partitioning when volume demands, but correctness — no double-spend, full audit — is the design's centre."

## Deep dive — derivations, edge cases and decision rules

A hot ledger account turns serialisation into a queueing problem. If every posting to one account must pass through a single ordered writer with service time $s$, maximum throughput is $1/s$, and mean delay grows sharply as arrival rate $\lambda$ approaches that ceiling. Sharding the account into $k$ sub-accounts raises posting capacity toward $k/s$, but the spendable balance becomes an aggregate:

$$B=\sum_{i=1}^{k}B_i,\qquad \text{debit allowed only if }B-\text{holds}\ge\text{amount}$$

That global check reintroduces coordination unless debits are assigned to sub-accounts with pre-allocated allowances. Netting is the alternative: record many obligations, settle only the net movement periodically, and accept intraday exposure limits. The design question is therefore not "can the database handle TPS?" but "where is the serial point, and what risk buys its removal?"

Consider a marketplace escrow account receiving $9{,}000$ buyer payments per minute during a sale, each requiring a balanced posting. If a single account row lock is held for $4$ ms including index updates, ceiling throughput is $250$ postings per second, or $15{,}000$ per minute, so utilisation is $60\%$ and delay is manageable. If fraud checks or balance-cache updates stretch lock hold to $10$ ms, capacity falls to $6{,}000$ per minute and the queue grows by $3{,}000$ payments per minute. Splitting escrow into $32$ seller-category sub-accounts, each with its own writer, restores headroom, but payout requires summing sub-balances and proving none is negative after refunds. Sensitivity is unforgiving: a $2$ ms increase in lock hold from $4$ to $6$ ms cuts capacity by one third. Moving non-ledger work outside the transaction is thus a correctness-preserving performance lever, whereas weakening isolation invites double-spend.

Edge cases include refunds arriving before capture settles, partial captures, chargebacks months later, and FX conversion where debit and credit currencies differ and rounding must land in a named rounding account. A provider webhook can report success for a payment the internal state machine marked expired. Manual adjustments bypassing journal rules destroy reconciliation. Idempotency keys reused with a different amount must be rejected, not replayed. Sanctions screening may freeze funds after authorisation, requiring a hold state that finance and support can explain. End-of-day cutoffs differ by currency and banking partner, so "settled" needs a jurisdiction-specific definition.

Use thresholds tied to contention and exposure. If one account's lock utilisation exceeds roughly $70\%$ at peak, then shard it, net obligations, or shorten the transaction before adding application servers. If sub-account allowances can be overdrawn in aggregate, then enforce a global reservation or accept and cap the credit exposure explicitly. If a provider response is ambiguous, then keep funds in a pending state and query status rather than guessing. If reconciliation breaks exceed a value or age threshold, then halt automated payouts for the affected rail until finance clears them. If a correction cannot be expressed as a reversing entry, then treat the request as a control failure requiring dual approval.

Reconciliation needs its own capacity model because breaks arrive in bursts after provider incidents. Suppose the marketplace processes $9{,}000$ payments per minute at peak and a settlement file contains $2.1$ million rows. Matching by provider reference, amount, currency, and value date should clear the overwhelming majority automatically; a break rate of $0.05\%$ still leaves about $1{,}050$ exceptions. If analysts clear $40$ breaks per hour each, that is roughly $26$ analyst-hours, manageable only if breaks are classified by cause and bulk-resolved when a single file defect explains hundreds. Age matters more than count: a small break touching payout eligibility can block sellers, while a large timing difference may self-clear next cycle. Track break value, age, rail, and root cause, and feed recurring causes back into state-machine design. Sensitivity is sharp when break rate rises to $0.5\%$, producing $10{,}500$ exceptions and turning a finance queue into a customer-support crisis.

### Sources
- [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html)
- [Stripe idempotent requests](https://docs.stripe.com/api/idempotent_requests)

## Cheat sheet
- Double-entry: Σ lines = 0 per entry; append-only; corrections reverse, never edit.
- Integer minor units + currency; no floats for money.
- Idempotency keys on every mutating API; dedupe webhooks by event ID.
- Serialise per account; deterministic lock ordering for transfers.
- Reconcile against provider settlement daily; breaks are a queue, not a surprise.

## Primary sources


- AWS Documentation, Choosing an AWS compute service (EC2, Lambda, ECS/EKS, Fargate, Batch): https://docs.aws.amazon.com/decision-guides/latest/decision-guides/choosing-aws-compute-service.html?tag=sekin0c-20
- Google Cloud Documentation, Select a managed container runtime environment (Cloud Run incl. functions, GKE Autopilot): https://cloud.google.com/architecture/select-managed-container-runtime-environment
- Microsoft Learn, Comparing AKS with other Azure container options (AKS Automatic, Container Apps, Functions): https://learn.microsoft.com/en-us/azure/aks/compare-container-options-with-aks
- Google Cloud Documentation, Gemini Enterprise Agent Platform name changes (Vertex AI -> Agent Platform, Agent Engine -> Agent Runtime, Vertex AI Search -> Agent Search, Vector Search 2.0 -> Agent Retrieval): https://cloud.google.com/gemini-enterprise-agent-platform/vertex-ai-name-changes
- Microsoft Learn, What is Foundry IQ? (Azure AI Search is now Foundry IQ; agentic retrieval): https://learn.microsoft.com/en-us/azure/foundry/agents/concepts/what-is-foundry-iq
