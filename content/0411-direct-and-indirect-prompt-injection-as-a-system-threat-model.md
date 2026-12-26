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

## Cheat sheet
- Model cannot reliably separate instruction from data; design blast radius, not just filters.
- Indirect injection via documents/tools/web is the scalable threat.
- Defence order: least privilege, confirmation, separation/provenance, validation, sandbox, classifiers, prompts.
- Scope agent credentials to the user; never broader.
- Adversarial suites per channel; assume some injections succeed.
