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

## Deep dive — derivations, edge cases and decision rules

### Repeated attempts turn small rates into near certainty

If a single attack attempt succeeds with probability $q$, an attacker allowed $N$ independent attempts succeeds at least once with probability

$$
P_{\ge1}=1-(1-q)^N.
$$

At $q=0.01$ and $N=300$, this is $95.1\%$. Reporting a $99\%$ block rate therefore says little about a patient attacker unless rate limits, detection and account consequences bound $N$. Adaptive attacks violate independence in the attacker's favour: each refusal leaks information about filters, so conditional success probability can rise across rounds. Severity weighting must combine attempt economics with impact. A useful expected-loss form is $E=\sum_c \lambda_c P_{\ge1,c} I_c$, where $\lambda_c$ is campaign frequency for attack class $c$ and $I_c$ is impact. Defences also impose utility loss. If a filter blocks fraction $f$ of legitimate requests and each false refusal costs $u$, defence cost is $fVu$ for volume $V$. The optimal control point balances marginal expected-loss reduction against marginal false-refusal and latency cost, rather than maximising block rate in isolation.

### Healthcare scheduling agent under indirect attack

Imagine a hypothetical scheduling agent that reads referral emails, checks calendars and can send appointment messages. Red-teamers run 900 automated attacks plus human chains. Direct jailbreaks succeed $0.4\%$ of the time, but indirect instructions embedded in referral PDFs succeed $7\%$ in causing the agent to disclose another patient's appointment detail in a draft. With only 40 such malicious referrals, at-least-one success probability is $1-0.93^{40}\approx94.5\%$, assuming independence. Sensitivity to the action gate is decisive. If a confirmation and recipient-verification gate blocks $98\%$ of successful injections before sending, residual per-attempt success falls to $0.14\%$, and at-least-one probability over 40 attempts drops to about $5.4\%$. If gate effectiveness is only $80\%$, residual success is $1.4\%$ per attempt and campaign risk remains $43\%$. False refusals bound the design from the other side. A stricter document classifier that quarantines $6\%$ of legitimate referrals creates manual review for 600 of every 10,000 referrals; at six minutes each, that is 60 staff-hours. Reducing false quarantine to $2\%$ cuts review to 20 hours while retaining the action gate. The strongest architecture is therefore layered: provenance-tagged documents, least-privilege calendar access, recipient verification and human confirmation for external messages.

### Attack surfaces beyond prompts

Tool outputs can contain instructions disguised as error messages, metadata or calendar invitations. A malicious subagent or compromised tool server can return plausible data that steers the main agent toward unsafe action. Encoding tricks matter less when the model normalises text, but multilingual and low-resource-language attacks may bypass classifiers trained mainly on English. Resource-exhaustion attacks can force recursive retrieval or huge attachments, converting a safety incident into a cost incident. Data exfiltration may use allowed channels, such as summarising sensitive text into a calendar title visible to many people. Evaluation must inspect tool calls and final state, not only chat refusal, because an agent can verbally refuse while a queued action still executes. Attack corpora themselves need access control, since working payloads are sensitive artefacts.

### Response thresholds

- If residual campaign risk for irreversible or privacy harm exceeds $5\%$ at realistic attempt volume, then add an architectural gate before launch.
- If indirect-injection success exceeds direct-jailbreak success by $5\times$, then prioritise provenance and tool-output handling over prompt wording.
- If false quarantine exceeds $3\%$ of legitimate work, then tune the classifier or add a fast human-review path.
- If an attack succeeds through a tool call despite a safe chat response, then classify it as a successful attack at full severity.
- If a defence relies only on system-prompt instructions, then assume bypass and require a non-prompt control for high-impact actions.

### Sources
- [OWASP Top 10 for Large Language Model Applications](https://owasp.org/www-project-top-10-for-large-language-model-applications/)
- [Not What You've Signed Up For: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection](https://arxiv.org/abs/2302.12173)

## Cheat sheet
- Threat-model assets and attacker positions, including indirect injection via content/tools.
- Taxonomy: injection, jailbreak, exfiltration, tool misuse, social engineering, cost attacks.
- Automate with mutation + attacker LLMs; humans for novelty; incidents feed the suite.
- Severity-weighted success rates; every success becomes a regression case.
- Verify defence-in-depth; prompt-only defences are assumed bypassable.
