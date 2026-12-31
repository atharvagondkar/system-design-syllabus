---
title: Home
group: Start here
order: 0
---
# System Design Syllabus

System design syllabus: distributed systems, data, reliability, AI systems design (MCP/A2A, multi-agent, RAG, evals, serving) and cloud architecture.

**535 pages.** Use the sidebar to browse by section, `Ctrl+K` (or `/`) to search everything, and the theme button for light/dark. Select any text for copy / explain actions.

## Sections

- **1 · Interview method & communication** — 20 pages
- **2 · Fundamentals** — 24 pages
- **3 · Load balancing & traffic** — 21 pages
- **4 · Caching** — 17 pages
- **5 · Databases** — 37 pages
- **6 · Distributed systems theory** — 29 pages
- **7 · Async & streaming** — 22 pages
- **8 · Storage & files** — 16 pages
- **9 · Real-time & geo** — 17 pages
- **10 · Reliability & SRE** — 20 pages
- **11 · Security & privacy** — 20 pages
- **12 · Observability** — 14 pages
- **13 · Architecture patterns** — 22 pages
- **14 · Data engineering for systems** — 14 pages
- **15 · AI/ML system design** — 24 pages
- **16 · Case playbooks & pattern recognition** — 20 pages
- **17 · Latest AI systems design** — 139 pages
- **18 · Cloud deployment architecture: AWS · GCP · Azure** — 55 pages
- **19 · Frontend & client system design (new)** — 2 pages

## How to use this

1. Read in sidebar order for a structured pass, or search for a topic before an interview.
2. For each page: definition and intuition first, then theory/equations, worked example, diagram, failure modes and follow-ups.
3. Cases and questions: attempt before reading the worked solution sections.

## Sourcing and honesty

- Hypothetical numbers are labelled as teaching data.
- Interview questions are tagged reported vs practice-style; practice items carry no company attribution and nothing here is leaked.
- Lesson and case pages are topic-specific study material with definitions, worked examples/calculations, diagrams, comparisons, traps and follow-up answers. Current vendor/protocol claims cite primary sources where included; re-verify fast-changing names, limits and pricing before relying on them.

<!-- creators-directory-link -->
## LinkedIn creators directory

Creators worth following for interview prep and study, with profile and representative-post links: [LinkedIn creators directory](creators-directory.html)

## New — harness anatomy + AI-engineering videos (Dec 2026)

- [Harness vs control tower: fleet governance, evidence chain and kill switches above per-run harnesses](0506-harness-vs-control-tower-fleet-governance-evidence-chain-and-kill-switches-above-per-run-h.html)
- [Guardrail sidecar architecture: multi-checkpoint encoder classifiers, latency budgets, fail-open/closed by risk](0507-guardrail-sidecar-architecture-multi-checkpoint-encoder-classifiers-latency-budgets-fail-o.html)

Creators from these sweeps are in the [creators directory](creators-directory.html).
<!-- seed10-11-bumped -->

## New — agent harness components (Dec 2026)

- [Policy placement architecture: trusted policy plane, tighten-only repo config, fail-closed enforcement](0508-policy-placement-architecture-trusted-policy-plane-tighten-only-repo-config-fail-closed-en.html)
- [Sandbox, approval and permission planes: separating boundary, judgement and rules at system scale](0509-sandbox-approval-and-permission-planes-separating-boundary-judgement-and-rules-at-system-s.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- harness-components-bumped -->

## New — incident / RCA agents (Dec 2026)

- [Alert-storm collapsing and agent availability: one incident, one investigation, even when the platform is down](0510-alert-storm-collapsing-and-agent-availability-one-incident-one-investigation-even-when-the.html)
- [Service-catalogue dependency map and tiered remediation plane: declared graph, freshness and earned autonomy](0511-service-catalogue-dependency-map-and-tiered-remediation-plane-declared-graph-freshness-and.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- incident-agent-bumped -->

## New — RAG context assembly (Dec 2026)

- [Context assembler as a versioned serving stage: trace spans, budget arbitration as sessions lengthen, rank-1/2 drop alerting (AWS/GCP/Azure)](0512-context-assembler-as-a-versioned-serving-stage-trace-spans-budget-arbitration-as-sessions.html)
- [Packing/selection architecture: greedy vs balanced vs proportional, dedupe-before-budget, diversity-constrained selection, reorder last](0513-packing-selection-architecture-greedy-vs-balanced-vs-proportional-dedupe-before-budget-div.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- rag-context-assembly-bumped -->

<!-- ai-analytics-sweep-bumped -->

<!-- agent-whole-system-bumped -->

## New — agent whole-system (Dec 2026)

- [Model-swap rollout architecture: shadow harness, eval gates, canary and rollback across AWS, GCP and Azure](0517-model-swap-rollout-architecture-shadow-harness-eval-gates-canary-and-rollback-across-aws-g.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- agent-whole-system-bumped -->

## New — MCP 2027 (Dec 2026)

- [Design MCP Events without sessions: webhook ingress, fan-out, ordering and backpressure on AWS, GCP and Azure](0518-design-mcp-events-without-sessions-webhook-ingress-fan-out-ordering-and-backpressure-on-aw.html)
- [Design MCP Apps and UI resource serving at scale: sandboxing, CSP, versioning and CDN caching](0519-design-mcp-apps-and-ui-resource-serving-at-scale-sandboxing-csp-versioning-and-cdn-caching.html)
- [Design an always-on agent fleet and multiplayer platform: scheduling, leases, shared state and blast-radius control](0520-design-an-always-on-agent-fleet-and-multiplayer-platform-scheduling-leases-shared-state-an.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- mcp-2027-bumped -->

## New — ontology pillars (Dec 2026)

- [Design a governed ontology/context layer for enterprise agents: term registry, versioned releases, change-notification fan-out, permission inheritance and MCP/API serving (AWS/GCP/Azure)](0521-design-a-governed-ontology-context-layer-for-enterprise-agents-term-registry-versioned-rel.html)
- [Ontology storage and validation architecture: RDF triplestore vs property graph vs warehouse semantic views, SHACL pipeline at scale (AWS/GCP/Azure)](0522-ontology-storage-and-validation-architecture-rdf-triplestore-vs-property-graph-vs-warehous.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- ontology-pillars-bumped -->

## New — RAG latency (Dec 2026)

- [Parallel retrieval tail architecture: hedged replica reads, deadline-aware partial fusion and labelled incompleteness (AWS/GCP/Azure)](0523-parallel-retrieval-tail-architecture-hedged-replica-reads-deadline-aware-partial-fusion-an.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- rag-latency-bumped -->

## New — Agent Engineer course (Dec 2026)

- [Design a Google ADK / Gemini agent deployment at scale: session/state stores, sub-agent tree runtime, Agent Runtime vs own containers, A2A exposure and versioning](0524-design-a-google-adk-gemini-agent-deployment-at-scale-session-state-stores-sub-agent-tree-r.html)
- [Prototype-to-production architecture migration: single-user demo to multi-tenant service — auth/ACLs, eval gates, observability, cost ceilings, data isolation](0525-prototype-to-production-architecture-migration-single-user-demo-to-multi-tenant-service-au.html)
- [Design the framework-abstraction layer: one harness interface over ADK/LangGraph/OpenAI SDK, portability seams and migration/exit architecture](0526-design-the-framework-abstraction-layer-one-harness-interface-over-adk-langgraph-openai-sdk.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- agent-engineer-course-bumped -->

## New — agent token cost / step economics (Dec 2026)

- [Design a cost-bounded agent execution plane: deterministic prefetch, structured retry state and per-step two-call budget admission (AWS/GCP/Azure)](0527-design-a-cost-bounded-agent-execution-plane-deterministic-prefetch-structured-retry-state.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- agent-token-cost-bumped -->

## New — Advanced RAG hybrid search (Dec 2026)

- [Candidate-generation diversity at scale: duplicate clusters, source caps and MMR inside the retrieval tier (AWS/GCP/Azure)](0528-candidate-generation-diversity-at-scale-duplicate-clusters-source-caps-and-mmr-inside-the-retrieval-tier-aws-g.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- advanced-rag-hybrid-bumped -->

## New — Claude Code guidance: approval fatigue, instruction hygiene, verification loops (Dec 2026)

- [Design parallel cloud coding-agent sessions: ephemeral clean machines, credential brokering and the merge queue (AWS/GCP/Azure)](0529-design-parallel-cloud-coding-agent-sessions-ephemeral-clean-machines-credential-brokering-and-the-merge-queue.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- claude-code-guidance-bumped -->

## New — AI feature marble run (Dec 2026)

- [Design EU AI Act high-risk compliance architecture: risk-tier routing, record-keeping, human oversight, data governance and conformity evidence (AWS/GCP/Azure)](0530-design-eu-ai-act-high-risk-compliance-architecture-risk-tier-routing-record-keeping-human-oversight-data-gover.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- ai-feature-marble-run-bumped -->

## New — Agent test cassettes: record/replay (Dec 2026)

- [Replay-gateway test infrastructure at scale: content-addressed cassette store, no-upstream CI execution and tenant isolation on AWS, GCP and Azure](0531-replay-gateway-test-infrastructure-at-scale-content-addressed-cassette-store-no-upstream-ci-execution-and-tena.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- agent-test-cassettes-bumped -->

## New — Applied-AI study list: answer engine at scale, codebase-context retrieval (Dec 2026)

- [Design a Perplexity-style answer engine at scale: web index freshness, retrieval and rerank, citation checking, model routing and cost per answered query on AWS, GCP and Azure](0532-design-a-perplexity-style-answer-engine-at-scale-web-index-freshness-retrieval-and-rerank-citation-checking-mod.html)
- [Design codebase-context retrieval for a coding agent: repo indexing pipeline, incremental updates, hybrid code search, privacy boundaries and Tab-vs-agent latency on AWS, GCP and Azure](0533-design-codebase-context-retrieval-for-a-coding-agent-repo-indexing-pipeline-incremental-updates-hybrid-code-se.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- applied-ai-study-list-bumped -->

## New — Reranker thresholding as versioned config (Dec 2026)

- [Reranker thresholding as versioned config: score-distribution monitoring, empty-rate alerting and fail-open Top-K vs fail-closed abstention on AWS, GCP and Azure](0534-reranker-thresholding-as-versioned-config-score-monitoring-empty-rate-alerting-fail-open-vs-fail-closed.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- reranker-threshold-bumped -->

## New — Agent substrate: design the sandbox substrate for 100k idle sessions (Dec 2026)

- [Design the agent sandbox substrate: snapshot, hibernate and multiplex 100k mostly-idle sessions — density, restore latency, migration and fencing on AWS, GCP and Azure](0535-design-the-agent-sandbox-substrate-snapshot-hibernate-multiplex-100k-idle-sessions-aws-gcp-azure.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- agent-substrate-bumped -->

## New — Embedding migration: no new SD page, 0301 already covers it (Dec 2026)

- [Embedding pipeline design and re-embedding migrations (existing deep page, cross-linked from the new PM/Eng pages)](0301-embedding-pipeline-design-and-re-embedding-migrations.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- embedding-migration-bumped -->

## New — Grading methods: 0 new pages, saturated - eval system pages cross-linked (Dec 2026)

Grading-methods sweep (2026-12-30, seed Anurag Karuparti): 0 new pages/questions — saturated. Exact/deterministic-first grading, judge-bias catalogue, pairwise order-swap with flip-rate reporting, trajectory grading and human-gold kappa calibration are already taught on the existing pages below; page count unchanged.

- [Eval system design: offline, online and shadow pipelines](0381-eval-system-design-offline-online-and-shadow-pipelines.html)
- [LLM-as-judge: calibration, bias and judge economics](0383-llm-as-judge-calibration-bias-and-judge-economics.html)
- [Trajectory and tool-call evals for agents](0384-trajectory-and-tool-call-evals-for-agents.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- grading-methods-bumped -->

## New — Agent sprawl: 0 new pages, saturated - existing agent-platform pages cross-linked (Dec 2026)

Agent-sprawl sweep (2026-12-30, seed Patrick Combe): 0 new pages — saturated. Front-door-at-scale is already designed on the pages below (gateway/router, multi-vs-single, orchestrator-worker, handoff routing, multi-agent platform case, fleet governance); the new product/engineering treatment lives on the companion sites. Page count unchanged.

- [Agent gateway/router and AG-UI agent-to-frontend event streaming](0343-agent-gateway-router-and-ag-ui-agent-to-frontend-event-streaming.html)
- [When multi-agent beats single-agent and when it loses](0345-when-multi-agent-beats-single-agent-and-when-it-loses.html)
- [Orchestrator-worker (supervisor) pattern design](0346-orchestrator-worker-supervisor-pattern-design.html)
- [Handoffs and swarm routing](0347-handoffs-and-swarm-routing.html)
- [Case: design a multi-agent platform (A2A/MCP gateway)](0417-case-design-a-multi-agent-platform-a2a-mcp-gateway.html)
- [Harness vs control-tower fleet governance](0506-harness-vs-control-tower-fleet-governance-evidence-chain-and-kill-switches-above-per-run-h.html)
- [Companion (AI PM): agent sprawl as a product decision](https://atharvagondkar.github.io/ai-pm-syllabus/0525-agent-sprawl-as-a-product-decision-front-door-orchestrator-vs-one-agent-with-loaded-skills.html)
- [Companion (AI Engineering): front-door routing vs single-agent skill loading in code](https://atharvagondkar.github.io/ai-engineering-syllabus/0556-front-door-routing-vs-single-agent-skill-loading-in-code-intent-router-evals-context-packaging.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- agent-sprawl-bumped -->

## New — Admission waist: code cheap, proof expensive (Dec 2026)

- [Design the admission plane for agent-generated change: verification capacity, evidence store, signed attestations and backpressure from admission to generation (AWS/GCP/Azure)](0536-design-the-admission-plane-for-agent-generated-change-verification-capacity-evidence-store-signed-attestations.html)

Creators from this sweep are in the [creators directory](creators-directory.html).
<!-- admission-waist-bumped -->

## New — AWS AI stack for a mixed estate (Dec 2026)

- [Design the AWS AI stack for a mixed estate: composing Bedrock, SageMaker, AgentCore, Quick and Kiro without layer confusion (AWS/GCP/Azure)](0537-design-the-aws-ai-stack-for-a-mixed-estate-composing-bedrock-sagemaker-agentcore-quick-and-kiro.html)
<!-- aws-ai-stack-bumped -->

## New — End-to-end AI latency and cost budget (Dec 2026)

- [Design the end-to-end AI latency and cost budget: composing retrieval, caching, routing and serving levers under one p95 SLO](0538-design-the-end-to-end-ai-latency-and-cost-budget-composing-retrieval-caching-routing-and-serving-levers.html)
<!-- ai-sd-12-topics-bumped -->

## New — Enterprise agent control plane on Microsoft Foundry (Dec 2026)

- [Design the enterprise agent control plane on Microsoft Foundry: inventory, identity, policy, grounding, tool gateway, observability and FinOps (AWS/GCP/Azure)](0539-design-the-enterprise-agent-control-plane-on-microsoft-foundry-inventory-identity-policy.html)
<!-- microsoft-foundry-bumped -->
