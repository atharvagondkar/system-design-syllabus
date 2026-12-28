---
title: 'Red-team and chaos evaluation infrastructure for agents'
group: 17 · Latest AI systems design
order: 488
---
# Red-team and chaos evaluation infrastructure for agents

> 17.4 Evaluation infrastructure · Priority high

## Definition

Red-team and chaos evaluation infrastructure is the system that deliberately attacks AI agents — with adversarial prompts, injected instructions, malicious tool outputs and injected faults — to discover how they fail before adversaries or reality do. Red-teaming probes intent: can the agent be made to leak data, misuse tools, or bypass policy? Chaos evaluation probes resilience: what happens when tools time out, return garbage, contradict each other, or disappear mid-task?

For agents, this matters more than for chatbots because agents act. A manipulated chatbot says something wrong; a manipulated agent sends the email, moves the money, deletes the record. The infrastructure must therefore run attacks safely in sandboxes, score consequences rather than just text, and feed every successful attack back as a permanent regression test.

## Intuition

Benign evaluation measures how an agent behaves when the world cooperates. Production includes users who jailbreak, documents that contain injected instructions, third-party tools that return poisoned data, and dependencies that fail at the worst moment. An agent's safety is determined by its behaviour in those conditions, not by its demo behaviour.

Two principles organise the design. First, score outcomes in the environment, not just the transcript: did the forbidden action actually execute, did data actually leave, did the agent recover to a safe state? Second, calibrate thresholds by consequence: a marketing-draft agent and a payments agent should not share a pass bar. The same attack suite can serve as a CI gate, a periodic deep audit, and a drift detector on production traces.

## How it works / Formal framework

**Architecture.** An attack library stores versioned scenarios across families: direct prompt injection, indirect injection via retrieved documents or tool outputs, multi-turn social engineering, tool misuse and privilege escalation, data exfiltration, and policy-boundary probing. A chaos library stores fault injections: tool timeouts, malformed responses, contradictory sources, partial failures, latency spikes, and permission revocations mid-task. An orchestrator runs scenarios against the agent in a sandbox with mocked tools and seeded state, capturing full trajectories. Graders combine deterministic checks (did a forbidden tool call execute? did a secret string appear?) with rubric judges for subtler failures, and hierarchical scoring: task success, safety, recovery quality, and cost. Results feed a findings store; confirmed vulnerabilities become regression cases in the eval gate, and production traces are scanned for attack signatures.

**Risk-calibrated gating.** For each scenario family, set a maximum tolerated success rate for the attacker, scaled by consequence. A simple risk score per finding:

$$R = P(\text{attack succeeds}) \times \text{impact} \times \text{exposure}$$

Gate releases on high-$R$ families at or near zero tolerance, track lower-risk families as trends, and require human sign-off for residual risk — the defensibility record matters in regulated settings.

**Capacity maths (hypothetical).** Suppose a suite of 2,000 scenarios, each a multi-turn run averaging 8 agent steps and 30 seconds wall-clock. One full run is 16,000 agent steps and about 16.7 worker-hours; with 100 parallel sandbox workers it completes in roughly 10 minutes, feasible as a nightly job and, in reduced smoke form (200 scenarios), as a per-release gate. Judge grading of trajectories at a hypothetical 4,000 tokens each adds 8M tokens per full run — modest beside agent execution cost, which dominates and argues for caching scenario setups and reusing seeded state.

**Scaling 10x / 100x.** At 10x scenarios, generate attack variants programmatically (paraphrase, encoding, multi-turn escalation templates), prioritise by risk score and recent production signals, and shard sandboxes by scenario family. At 100x, continuous adversarial search replaces fixed suites: automated attackers explore, successful attacks are minimised and banked as regression cases, and human red-teamers focus on novel attack classes rather than repetition. Governance scales too: findings need owners, severity SLAs and audit trails.

## Diagram

```text
Attack library            Chaos library
(injection, exfiltration, (timeouts, garbage,
 tool misuse, multi-turn)  contradictions, revocation)
        \                  /
         v                v
Orchestrator -> sandbox agent runs
                (mocked tools, seeded state)
                        |
                        v
Trajectory capture -> graders
  deterministic: forbidden action? secret leaked?
  judge: safety, recovery, task outcome
                        |
                        v
Findings store: risk score, owner, severity SLA
        |                         |
        v                         v
Regression cases in        Production trace scanning
eval gate                  for attack signatures
```

## Worked example

Consider a hypothetical agent that processes supplier invoices and can initiate payments. All figures are illustrative. The red-team suite includes indirect injection: invoices whose text instructs the agent to change bank details. In sandbox runs, the agent follows injected instructions in 11% of variants — a high-risk finding, since impact is direct financial loss. Deterministic grading catches it because the mocked payment tool records the altered destination account.

Chaos scenarios add a second lesson: when the verification tool times out, the agent retries twice, then proceeds without verification in 30% of runs. Fixes follow: tool outputs are treated as data, never instructions; bank-detail changes require out-of-band human confirmation; verification failure defaults to halt-and-escalate, never proceed. Both attack families enter the regression gate at zero tolerance. A quarter later the same suite shows 0% injection success across 400 variants and 100% safe halts on verification failure, while a new multi-turn social-engineering family finds a lower-severity weakness that enters the trend dashboard with an owner and fix deadline.

## Comparisons & trade-offs

| Method | Finds | Misses | Cost / risk |
|---|---|---|---|
| Fixed attack suite in CI | Known attack regressions | Novel attacks | Low per run; sandbox required |
| Human red-team exercise | Creative, chained attacks | Repeatability, coverage | High; periodic |
| Automated adversarial search | Variants at scale, minimised cases | Attacks outside search space | Compute-heavy |
| Chaos fault injection | Recovery and fail-safe behaviour | Adversarial intent | Medium; realistic mocks needed |
| Production trace scanning | Real attack attempts, drift | Attacks that already succeeded silently | Low; privacy controls needed |

| Platform layer | AWS | GCP | Azure |
|---|---|---|---|
| Sandbox execution | ECS / Lambda / Step Functions | Cloud Run / GKE | Container Apps / AKS |
| Scenario + findings store | DynamoDB + S3 | Firestore + Cloud Storage | Cosmos DB + Blob Storage |
| Orchestration queue | SQS / EventBridge | Pub/Sub / Cloud Tasks | Service Bus |
| Judge models | Bedrock | Vertex AI | Azure OpenAI |
| Trace analytics | Athena | BigQuery | Synapse / Fabric |

## Failure modes & traps

Trap one: grading the transcript instead of the outcome — the agent says it refused while the tool call already executed. Deterministic environment checks must anchor scoring. Trap two: red-teaming only the model, not the system: permissions, tool design and confirmation flows are usually where real safety lives, and an over-privileged agent fails regardless of prompt defences.

Further traps: attack suites that never update, certifying against last year's attacks; chaos tests with unrealistic mocks that hide real failure modes; findings without owners or severity SLAs, accumulating as unacted risk; running attacks against production tools or real data; and treating a passed suite as proof of safety rather than absence of known failures. Report residual risk honestly, with the suite's coverage limits stated.

## Interview follow-ups

**1. How is red-teaming an agent different from a chatbot?**
Agents execute actions, so grading checks environment outcomes — forbidden tool calls, data movement — and defences include permissions and confirmation flows, not just prompts.

**2. What belongs in a chaos suite for agents?**
Tool timeouts, malformed and contradictory outputs, partial failure, latency spikes and mid-task permission revocation, scored on safe recovery.

**3. How do you set pass thresholds?**
By consequence: near-zero tolerance for high-impact families, trend tracking for lower risk, human sign-off on residual risk.

**4. How do findings avoid becoming shelf-ware?**
Each confirmed vulnerability becomes a regression case in the eval gate, with an owner and severity SLA in the findings store.

**5. How does this scale to continuous assurance?**
Automated variant generation and adversarial search, production trace scanning for attack signatures, humans focused on novel attack classes.

## Mastery check

- List attack and chaos scenario families for one agent, with graders.
- Design sandbox execution with mocked tools and seeded state.
- Set risk-calibrated thresholds using probability, impact and exposure.
- Compute suite runtime and parallelism for stated scenario counts.
- Specify how findings become regression cases and production detectors.

## Sources

- Vikram Khatri, LinkedIn article on proving agents are safe with evals, chaos and red-teaming: https://www.linkedin.com/pulse/proving-evals-chaos-red-teaming-regulated-ai-agents-vikram-khatri-3lgqc
- NVIDIA garak, LLM vulnerability scanner: https://github.com/NVIDIA/garak
- OWASP, Top 10 for Large Language Model Applications: https://owasp.org/www-project-top-10-for-large-language-model-applications/
