---
title: Agent backpressure, rate limits and fairness across tenants
group: 17 · Latest AI systems design
order: 353
---
# Agent backpressure, rate limits and fairness across tenants

> 17.2 Multi-agent systems design · Priority P1

## Definition

**Backpressure** is the mechanism by which a system under load slows or sheds incoming work instead of collapsing: bounded queues, admission control, and signals to producers to wait. For agents, **rate limits** cap requests, tokens, tool calls, and concurrency per tenant, user, and provider, and **fairness** ensures one tenant's burst cannot starve others sharing model-provider quotas, tool capacity, and compute. The unit of limiting is different from classic APIs: an agent run is not one request but a minutes-long process consuming tokens, tool calls, and dollars, so limits must apply to runs, concurrency, and spend — not just requests per second.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| tenants / requests |     | admission + fair   |     | agent/model        |
|                    | --> | queue              | --> | capacity           |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- backpressure signal ----+
```

## Intuition

Model providers impose hard ceilings (tokens per minute, requests per minute per account). Every tenant's agents draw from that shared pool. Without fairness, one tenant's batch job at 9 a.m. eats the quota and every interactive user gets 429s — the noisy-neighbour problem, amplified because agent runs hold resources for minutes. Backpressure done well converts overload from cascading failure (timeouts, retries, more load) into graceful delay or explicit rejection with a retry-after signal.

## How it works

Layer the controls. **Admission:** before starting a run, check tenant quotas — concurrent runs, runs per hour, token/dollar budget for the period — and either admit, queue, or reject with a clear reason. **In-run limits:** per-run token, step, tool-call, and wall-clock ceilings enforced by the harness; a run that hits its ceiling degrades or stops rather than consuming unbounded shared capacity. **Provider protection:** a global token bucket per provider/model matching the account's TPM/RPM limits, with requests scheduled through it; this turns provider 429s from surprises into managed queueing. **Fair scheduling:** when demand exceeds capacity, allocate by weighted fair queueing across tenants (weights by plan tier), and prioritise interactive runs over batch runs — separate queues with reserved capacity shares.

```
provider capacity C tokens/min; tenant weights w_i
fair share_i = C x w_i / sum(w over active tenants)
admit run if: tenant_concurrency < cap AND budget_left > est_run_cost
queue with deadline: if wait > deadline, reject with retry-after (don't queue forever)
```

**Load shedding order** under pressure: reject new batch runs first, then degrade model tier for low-priority work, then queue interactive runs briefly, and only as a last resort reject interactive work. **Retry discipline** is part of backpressure: clients and agents retrying aggressively convert a limit into a storm, so mandate exponential backoff with jitter and honour retry-after. Queue design details: bounded length (an unbounded queue is just delayed failure), per-tenant queue caps so one tenant cannot fill the queue itself, and deadlines on queued runs so stale work expires instead of executing pointlessly.

Metrics that matter: queue wait by tenant and priority, rejection rate, provider quota utilisation, fairness deviation (actual share vs weighted share), and cost per tenant per period against budget.

## Worked example

Hypothetical: provider limit 2M tokens/minute; three tenants with weights 5:3:2. Under contention their fair shares are 1M, 600k, and 400k tokens/minute. Tenant A launches a batch of 500 runs each wanting 50k tokens — 25M tokens total. Without controls it saturates the provider for ~12 minutes and B and C's interactive users fail. With fair queueing, A gets its 1M/minute share (batch finishes in ~25 minutes), B and C keep their shares, and interactive queues stay short. Admission also caps A's concurrent runs at, say, 40, so its queued runs wait in *its* queue, not in shared provider capacity. The trade is explicit: A's batch is slower, everyone else's product keeps working.

## Comparisons & trade-offs

| Mechanism | Controls | Strength | Weakness |
|---|---|---|---|
| Per-tenant concurrency caps | Parallel runs | Simple, bounds resource holding | Ignores run size variance |
| Token/dollar budgets | Total spend per period | Direct cost protection | Bursts within budget still possible |
| Global provider token bucket | TPM/RPM compliance | Prevents provider 429 storms | Needs fair division among tenants |
| Weighted fair queueing | Share under contention | Provable fairness by tier | Scheduling complexity |
| Priority queues (interactive > batch) | Latency for users | Protects UX | Batch starvation without reserved share |
| Load shedding / rejection | Overload survival | Fast, explicit failure | Lost work; needs retry-after contract |

## Failure modes & traps

- **Limiting requests, not tokens:** one run can consume 100× another; RPS limits alone do not protect quota or budget.
- **Unbounded queues:** latency grows until queued runs are worthless; bound length and attach deadlines.
- **Retry storms:** agents and clients retrying 429s immediately multiply load; backoff with jitter, honour retry-after, cap attempts.
- **Fairness only at admission:** a tenant admitted fairly can still hog via huge runs; in-run ceilings complete the picture.
- **Batch starving interactive (or vice versa):** separate classes with reserved shares, not one FIFO queue.
- **Silent degradation:** quietly switching tenants to a weaker model under load breaks trust; degrade by policy, visibly in metrics and ideally to the tenant.

## Interview follow-ups

**Q: Why are agent rate limits different from API rate limits?** A: Runs are long-lived and variable-cost; you limit concurrency, tokens, tool calls, and dollars per tenant, not just requests per second.

**Q: How do you divide a provider quota fairly?** A: Weighted fair queueing over a global token bucket, weights by plan tier, with per-tenant concurrency caps and queue bounds.

**Q: Queue or reject under overload?** A: Queue briefly with deadlines for interactive work; reject batch early with retry-after. Unbounded queueing is delayed failure.

**Q: How do you stop retry storms?** A: Backoff with jitter, retry-after compliance, attempt caps, and circuit breakers per provider — enforced in the harness, not left to prompts.

**Q: What fairness metric do you report?** A: Actual token share versus weighted fair share per tenant during contention, plus queue wait and rejection rate by class.

## Deep dive — derivations, edge cases and decision rules

### Token buckets, burst debt, and queueing delay

A token bucket with refill rate $r$ and capacity $b$ admits a burst of $b$ instantly, then enforces average rate $r$. The burst is borrowed from the future: after a full-bucket burst, the bucket needs $b/r$ seconds to refill, during which sustained demand above $r$ queues. Sizing $b$ is therefore choosing how much unfairness-in-time you permit. Fair division under contention is a max-min allocation: raise all tenants' shares together until some hit their demand, then redistribute the remainder — the water-filling solution that weighted variants generalise with weights $w_i$.

Queueing delay follows Little's law:

$$L = \lambda W$$

with arrival rate $\lambda$ runs per minute and mean run duration $W$ minutes, mean concurrent runs $L$ is fixed regardless of scheduling cleverness. If $\lambda = 30$ and $W = 4$, the system holds 120 concurrent runs on average; a concurrency cap of 80 does not reduce work, it moves 40 runs into a queue whose wait grows until arrivals slow. Utilisation near capacity is the danger zone: in simple queueing models mean wait scales like $1/(1-\rho)$ for utilisation $\rho$, so moving from $\rho = 0.8$ to $\rho = 0.95$ multiplies waiting roughly fourfold. Headroom is a latency feature, not waste.

### Second example: three product lines, one provider quota

Hypothetical: a platform serves interactive copilots, nightly document summarisation, and a data-extraction API from one provider account capped at 3M tokens per minute. Weights are 6:2:2, so contended shares are 1.8M, 600k, and 600k tokens per minute. At 21:00 the summarisation job submits 900 documents averaging 40k tokens: 36M tokens, an hour of its fair share. Interactive traffic simultaneously needs 1.2M per minute, below its 1.8M share, so work-conserving scheduling lends the unused 600k to summarisation, finishing it in about 30 minutes without touching extraction's share.

Sensitivity: remove work conservation (strict partitions) and summarisation takes the full hour while 600k tokens per minute of quota sit idle — fairness bought with waste. Remove weights instead (first-come-first-served) and the batch, arriving as one burst, can occupy most of the quota for 12 minutes, pushing interactive p95 latency from seconds to minutes. If interactive demand grows to 2.4M per minute, above its weighted share, no scheduling policy satisfies everyone: the choices are raising quota, shedding batch to a cheaper model tier, or accepting interactive queueing — and the weights decide who feels it first.

### Edge cases in multi-tenant limiting

- **Token-estimate error:** admission uses estimated run cost, but actual runs vary tenfold; reserve against p80 estimates and settle against actuals, or tenants learn to lowball.
- **Priority inversion:** a low-priority run holding a scarce tool connection blocks interactive runs; preempt or time-slice tool access, not just model quota.
- **Fairness across time zones:** daily budgets reset at midnight UTC punish tenants whose business day straddles the reset; use rolling windows.
- **Starvation by small runs:** thousands of tiny runs from one tenant exhaust request-rate limits while token share looks fair; limit both dimensions.
- **Degradation opacity:** silently routing a tenant to a smaller model under load corrupts their evals; expose tier in response metadata.

### Decision rules

- If utilisation of provider quota exceeds 0.85 sustained in peak windows, then add quota, shed batch, or tier models; queueing delay will otherwise dominate user experience.
- If a tenant's burst capacity $b$ exceeds about five minutes of its fair share, then shrink the bucket; larger bursts are just scheduled unfairness.
- If queued wait would exceed the run's deadline, then reject immediately with retry-after rather than executing stale work.
- If interactive and batch share capacity, then reserve a floor share for each class and lend only the surplus.
- If fairness deviation (actual versus weighted share during contention) exceeds 10% for an hour, then treat it as a scheduling bug, not a demand pattern.

### Sources

- [OpenAI API documentation — Rate limits](https://developers.openai.com/api/docs/guides/rate-limits)
- [Google SRE Book chapter on handling overload](https://sre.google/sre-book/handling-overload/)

## Cheat sheet

- Limit runs, concurrency, tokens, tool calls, dollars — not just RPS.
- Global provider token bucket; divide by weighted fair queueing.
- Bounded queues with deadlines; per-tenant queue caps.
- Shed batch first, degrade by policy, protect interactive capacity.
- Backoff + jitter + retry-after; cap retry attempts.
- In-run ceilings complement admission control.
