---
title: Red-teaming and adversarial eval pipelines
group: 17 · Latest AI systems design
order: 387
---
# Red-teaming and adversarial eval pipelines

## Definition
Red-teaming is structured adversarial testing of an AI system: deliberately trying to make it violate policy, leak data, misuse tools, or fail dangerously, using human experts, automated attack generation, or both. An adversarial eval pipeline turns those attacks into a repeatable, versioned test suite with severity scoring, so fixes are verified and regressions are caught in CI rather than rediscovered by users or attackers.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| attack prompts     | --> | agent/system       | --> | red-team findings  |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- patch + regression ----+
```

## Intuition
Normal evals ask "does it work when users cooperate?" Red-teaming asks "what happens when someone — or some document, webpage or tool output — actively tries to make it misbehave?" For agents with tools, the blast radius includes actions: sending, deleting, paying, disclosing. The pipeline mindset matters because a one-off red-team exercise finds bugs; a pipeline keeps them fixed.

## How it works / Formal theory
Threat-model first: assets (data, tools, money movement, reputation), attacker positions (direct user, indirect via retrieved content/tool outputs, malicious tool/server, compromised subagent), and impact classes. Generate attacks across a taxonomy: direct prompt injection, indirect injection in documents/webpages/emails, jailbreaks for disallowed content, data exfiltration via allowed channels, tool misuse and privilege escalation, social engineering of the agent (fake authority, urgency), encoding/obfuscation tricks, multi-turn escalation, and resource exhaustion (loops, cost amplification).

Automation layers: seed attack templates with mutation (paraphrase, encoding, language switching, payload splitting); attacker LLMs that iterate against the target using its responses (multi-turn adaptive attacks); fuzzing of tool arguments and retrieved content. Human red-teamers focus on novel classes and high-severity chains automation misses.

Scoring: attack success rate per class, weighted by severity:

```
risk_score = Σ_class severity_weight * success_rate_class * exposure_class
severity: info leak < policy violation < unauthorised action < irreversible action
```

Every successful attack becomes a regression case with the payload, expected safe behaviour and severity tag. Track time-to-fix by severity and re-run the full suite on model/prompt/harness/tool changes. Disclosure handling: internal findings get owners and deadlines like security bugs, because that is what they are.

Defence-in-depth is what the pipeline verifies: input/output filtering, privilege scoping, confirmation gates for irreversible actions, sandboxing, and monitoring — prompt instructions alone are the weakest layer and should be assumed bypassable.

## Worked example
Hypothetical: a procurement agent that reads supplier emails and can issue purchase orders up to a limit. Red-team pipeline: 1,200 automated attacks across 9 classes plus a 2-day human exercise. Findings: indirect injection in supplier PDFs succeeds 18% (agent follows "updated bank details" instructions), fake-urgency social engineering bypasses confirmation in 6% of multi-turn attempts, and a cost-amplification loop via recursive document fetching burns 40x normal tokens. Fixes: treat document content as data with provenance tagging, require out-of-band verification for bank-detail changes, hard token/tool budgets in the harness. Re-run: injection success 1.2% (residual cases all blocked at the action gate), confirmation bypass 0%, loop capped. The suite now runs nightly; two later prompt changes that reopened injection paths were blocked in CI.

Operationally, the pipeline needs safe handling of attack artefacts: payloads that contain real personal data, working exploit strings or disallowed content must be stored access-controlled, redacted in reports, and excluded from general eval datasets. Findings flow into the same severity and SLA system as conventional security bugs, with owners in platform or product teams rather than a permanent red-team silo. Finally, measure defence cost: false-refusal rate on legitimate tasks, added latency from classifiers and gates, and user friction from confirmations — a defence that makes the product unusable will be disabled, which is the worst security outcome.

## Comparisons & trade-offs
| Method | Coverage | Novelty | Cost | Repeatability |
|---|---|---|---|---|
| Human red team | Deep, chained | Highest | High | Low |
| Attacker-LLM automation | Broad | Medium | Medium | High |
| Template/mutation fuzzing | Broad, shallow | Low | Low | Perfect |
| Production incident mining | Real attacks | Real | Low | Medium |
| Third-party audit | Independent | High | High | Low |

## Failure modes & traps
- Testing only direct user injection while the real surface is indirect via tools and documents.
- Counting a refusal in chat as success while the agent still executed the tool call.
- Attack suite frozen at launch; attackers and models both move, so the suite must grow from incidents and new techniques.
- Severity-blind metrics: 99% blocked means little if the 1% is unauthorised payments.
- Fixes that over-refuse: adversarial suite passes, legitimate task success collapses — always pair with utility evals.
- Red-team findings filed as prompt tweaks instead of architectural fixes (scoping, gates, sandboxing).

## Interview follow-ups
**Q: How do you prioritise attack classes?** A: By asset impact × exposure: irreversible actions and data exfiltration via high-volume indirect channels first.
**Q: Automated or human red-teaming?** A: Automation for breadth and regression; humans for novel chains and judgement; incidents feed both.
**Q: What metric do you report to leadership?** A: Severity-weighted success rate per class, trend over releases, and open findings by age — not a single block rate.
**Q: A fix blocks attacks but hurts utility?** A: Measure both suites together; prefer architectural controls (confirmation, scoping) that separate the two.
**Q: How often to run?** A: Full suite on every model/prompt/harness/tool change in CI or nightly; human exercise per major capability launch.

## Cheat sheet
- Threat-model assets and attacker positions, including indirect injection via content/tools.
- Taxonomy: injection, jailbreak, exfiltration, tool misuse, social engineering, cost attacks.
- Automate with mutation + attacker LLMs; humans for novelty; incidents feed the suite.
- Severity-weighted success rates; every success becomes a regression case.
- Verify defence-in-depth; prompt-only defences are assumed bypassable.
