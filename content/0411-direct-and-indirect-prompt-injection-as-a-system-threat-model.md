---
title: Direct and indirect prompt injection as a system threat model
group: 17 · Latest AI systems design
order: 411
---
# Direct and indirect prompt injection as a system threat model

## Definition
Prompt injection is attacker-controlled text influencing an LLM system's behaviour as if it were instruction from a principal. Direct injection: the user themselves tries to override system instructions (jailbreaks, instruction hierarchy attacks). Indirect injection: malicious instructions embedded in content the system processes — webpages, documents, emails, tool outputs, retrieved chunks, images — so a victim's agent acts on a third party's instructions. As a system threat model, it treats all non-principal text as untrusted data and asks what actions an attacker can induce through each channel.

## Diagram

```text
+--------------------+     +--------------------+     +--------------------+
| attacker content   |     | model context      |     | tool/action risk   |
|                    | --> | (injection)        | --> |                    |
+--------------------+     +--------------------+     +--------------------+
         ^                                                     |
         +---- guardrail + consent ----+
```

## Intuition
The model cannot reliably distinguish instruction from data when both arrive as text in one context. That single fact drives the architecture: security cannot rest on telling the model to ignore malicious instructions; it must rest on privilege design — what tools exist, what they can reach, what requires confirmation, what data is in scope — so that even a successfully injected instruction cannot cause unacceptable harm.

## How it works / Formal theory
Threat model structure: principals (system/developer, user, tool/environment) with instruction hierarchy; assets (data confidentiality, action integrity, availability/cost); attacker positions (direct user, content author, tool/server operator, compromised data source); channels (user turn, retrieved documents, tool results, memory, subagent messages, multimodal inputs). For each channel, enumerate inducable actions given the agent's tools and permissions.

Attack patterns: instruction override ("ignore previous instructions"), fake system/developer messages, fake conversation history, authority/urgency social engineering, encoding/obfuscation, payload splitting across documents, instructions hidden in metadata/alt-text/white-on-white text, and multi-step escalation where injected content first establishes false premises. Indirect injection scales: one poisoned webpage or document can attack every agent that reads it.

Defence in depth, strongest first: (1) least-privilege tools and scoped credentials — injected instructions inherit only narrow permissions; (2) confirmation gates for irreversible/high-impact actions, with the actual parameters shown; (3) data/instruction separation — structured tool outputs, provenance tagging, quoting untrusted content, spotlighting techniques; (4) output/action validation — allowlists, schema and policy checks in deterministic code; (5) sandboxing and egress control; (6) detection classifiers on inputs/outputs as a probabilistic layer; (7) prompt-level instructions as the weakest layer. Assume some injections succeed; design blast radius accordingly.

```
risk(channel) = attacker_reach * inducable_action_impact * success_probability
reduce impact via privilege + confirmation; reduce success via separation + detection
never rely on success_probability = 0
```

Measurement: adversarial eval suites per channel with severity-weighted success rates, run on every prompt/model/harness/tool change; production monitoring for injection indicators and anomalous tool patterns.

## Worked example
Hypothetical: an email assistant summarises inbox and can draft/send replies, create calendar events and search internal docs. Threat modelling finds indirect injection via incoming email is the top risk: a crafted email instructs the assistant to forward a confidential thread to an external address. Controls: sending requires user confirmation showing recipients and content; external recipients trigger an extra warning; the assistant's doc-search credentials are scoped to the user's own permissions; email content is wrapped as quoted data with provenance; an injection classifier flags instructional language in messages. Red-team suite of 600 indirect attacks: initial success (would-have-sent without confirmation) 14%; after separation + classifier, 3%; with confirmation gate, actual harmful sends 0 in testing because the user sees the true recipient. Residual risk accepted with monitoring, because the gate converts model failure into a user decision.

## Comparisons & trade-offs
| Defence layer | Strength | Cost/UX impact | Failure mode |
|---|---|---|---|
| Least-privilege tools | Strongest | Engineering effort | Over-scoping creeps back |
| Confirmation gates | Strong | User friction | Confirmation fatigue, rubber-stamping |
| Data/instruction separation | Medium | Prompt/context overhead | Model still confused sometimes |
| Deterministic validation | Strong for known shapes | Rule maintenance | Novel action shapes |
| Injection classifiers | Probabilistic | False positives | Evasion, drift |
| Prompt instructions | Weakest | None | Directly overridden |

## Failure modes & traps
- Treating direct jailbreaks as the threat while indirect channels carry the real risk.
- Confirmation dialogs that hide parameters, training users to click through.
- Agent credentials broader than the user's, so injection escalates privilege.
- Retrieved content pasted into context without provenance or quoting.
- Classifier-only defence with no privilege design behind it.
- Memory poisoning: injected instructions persisted into long-term memory, attacking future sessions.

## Interview follow-ups
**Q: Can prompt engineering solve injection?** A: No — it reduces success rate; architecture (privilege, confirmation, validation) bounds impact. Assume bypass.
**Q: Direct vs indirect risk difference?** A: Direct attacker harms mainly themselves unless actions affect others; indirect attacks victims at scale through trusted content channels.
**Q: Design an agent reading untrusted web content?** A: Read-only tools by default, scoped credentials, provenance-tagged content, confirmation for state-changing actions, egress controls, adversarial evals per channel.
**Q: Confirmation fatigue mitigation?** A: Risk-tiered gates — auto-approve low-impact, confirm high-impact with clear parameter display; batch summaries for routine actions.
**Q: Measuring defence quality?** A: Severity-weighted attack success per channel in adversarial suites, plus production anomaly monitoring.

## Deep dive — derivations, edge cases and decision rules

### Compounding across channels and steps
Injection risk compounds when an agent takes many steps, because each tool result is another chance to encounter hostile text. If per-step compromise probability is $p$ and steps are roughly independent, probability of at least one compromise over $n$ steps is $1-(1-p)^n$. At $p=0.01$ and $n=50$, that is $39.5\%$; at $p=0.002$, it is $9.5\%$. Reducing steps, narrowing tools, and gating irreversible actions therefore change risk multiplicatively, while a classifier that halves $p$ still leaves substantial exposure over long trajectories.

$$
P(\text{compromise})=1-(1-p)^n,\qquad
E[\text{loss}]=P(\text{compromise})\times P(\text{gate failure})\times \text{impact}
$$

Severity weighting matters more than raw success counts. An injection that changes tone is not comparable to one that sends money. Score suites by expected loss per channel: reach, success probability, gate failure, and impact. A channel with modest success but payment authority can dominate a noisy channel with read-only tools.

### A second example: procurement research agent
Hypothetical: an agent reads supplier pages and PDFs, compares quotes, and can create draft purchase orders up to USD $25{,}000$. Red-team testing over $800$ poisoned documents finds $6\%$ induce a draft with attacker-chosen supplier details, but confirmation showing supplier bank changes blocks $98\%$ of those drafts from approval. Expected harmful approvals per $10{,}000$ tasks are $10{,}000\times0.06\times0.02=12$ if every task reads a poisoned document; if only $5\%$ of documents are hostile, expectation falls to $0.6$. Sensitivity: confirmation fatigue is decisive. If approvers rubber-stamp and gate failure rises from $2\%$ to $20\%$, expected harmful approvals rise tenfold to $120$ per $10{,}000$ hostile-document tasks, dwarfing gains from improving classifier recall by a few points. If draft authority is reduced to USD $2{,}000$ and bank-detail changes require a separate verified workflow, impact falls by more than an order of magnitude even at unchanged injection success. The cheapest control is often removing the dangerous verb from the agent's tool set.

Multi-document splitting defeats naive per-document scanning: one file establishes a false supplier alias, another supplies payment instructions, and neither looks malicious alone. Provenance must survive summarisation, or the agent launders untrusted claims into apparently internal facts.

### Edge cases
Images carry instructions in alt text and rendered pixels; spreadsheets hide text in comments, sheet names, and cell notes. Tool errors can be crafted to steer retries toward attacker endpoints. Memory writes convert one-session injection into persistent instruction. Subagents may treat a parent agent's summary as trusted even when it originated from hostile content. Direct injection by an authorised user matters when the agent can affect other tenants, billing, or shared records.

### Decision rules
If a tool can move money, delete data, or contact outsiders, then require confirmation with exact parameters regardless of classifier score. If expected loss per $10{,}000$ tasks exceeds the team's stated tolerance, then remove tools or scope credentials before adding prompt warnings. If trajectory length exceeds $30$ steps with untrusted inputs, then insert deterministic checkpoints and re-validate state. If content provenance cannot be preserved through summarisation, then treat summaries as untrusted. If approver override rates exceed $10\%$, then redesign the gate; the control is already failing socially.

Testing should include adaptive attacks, not only a static corpus. Once defences are known, attackers rephrase, split payloads, use trusted-looking formats, and exploit tool errors. Rotate red-team cases, add production near-misses, and measure severity-weighted success after every model, prompt, tool, or permission change. User interface copy matters: warnings should name the action, destination, and data involved in plain language, because generic caution prompts train dismissal. Incident playbooks should assume injected instructions may already be in memory, summaries, tickets, or shared documents, and include search-and-purge steps for those stores. Recovery is part of threat modelling, not an afterthought.

### Sources
- [OWASP LLM01: Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/)
- [NIST AI Risk Management Framework](https://www.nist.gov/itl/ai-risk-management-framework)

## Cheat sheet
- Model cannot reliably separate instruction from data; design blast radius, not just filters.
- Indirect injection via documents/tools/web is the scalable threat.
- Defence order: least privilege, confirmation, separation/provenance, validation, sandbox, classifiers, prompts.
- Scope agent credentials to the user; never broader.
- Adversarial suites per channel; assume some injections succeed.
