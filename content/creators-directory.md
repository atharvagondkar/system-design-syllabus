---
title: LinkedIn creators directory — System Design
group: LinkedIn creators directory
order: 9000
---
# LinkedIn creators directory — System Design

LinkedIn creators worth following for interview preparation and study, researched 2026-12-28 from public posts. Seed authors (the posts this question bank started from) are listed first. Filtered to system design; the full directory lives on the AI Interview Questions site.

> Honesty notes: profile links are given only where the exact profile URL appeared in a source; otherwise only the verified post link is shown and no profile URL was guessed from a post slug. `reported` means the author claims a question was asked — that claim is the author's, not independently verified. `curated` is the author's own list/framework; `practice` is a mock or worked example. Company attributions are author claims. Dates are search-index labels from 2026-12-28 unless a publish date was shown. Questions are paraphrased, not copied; nothing here is leaked material, and no creator is affiliated with this site.

**47 creators** in this directory.

## Seed authors first

- **Akhila G** (seed author) — agent compounding error; MCP tool-schema token bloat; prompt-injection defence for tool-calling agents; agent cost forensics; regulated/on-prem GenAI architecture; PII scrubbing/audit; refusal/fallback design; retrieval metrics (MRR/NDCG/faithfulness).
  [LinkedIn profile](https://www.linkedin.com/in/akhila-g) · [Representative post](https://www.linkedin.com/posts/akhila-g_225-ai-engineer-interview-activity-7535527267037507585-eI8E) · interview · seed author · 7 traced post(s) in dossier

## System Design — interview-question creators (19)

- **Bharat Mishra** — AI system-design case. worked dialogue: design internal-documents assistant that is accurate, secure, fast; RAG pipeline, hallucination controls (top-k, reranking, citations), caching/streaming/logging, then follow-up: LLM cost too high — smaller models, cache, top-k optimisation, fine-tune small model
  [Representative post](https://www.linkedin.com/posts/bharat-mishra-974a6b1b6_aiengineer-llm-rag-activity-7455574069489623041-4rtq) · interview · practice (simulated case) · Last Updated 242 days ago
- **Shivam Saini** — RAG system design at scale. design end-to-end enterprise RAG (two pipelines); scale to millions of documents/thousands of concurrent users (independent scaling of ingestion/retrieval/generation); frequent document updates (incremental ingestion). Related: multi-document answers, document-level access control, structured+unstructured hybrid routing
  [Representative post](https://www.linkedin.com/posts/shivamtnd7_aiengineering-rag-systemdesign-activity-7538848075243544576-cDUD) · interview · curated/practice · Last Updated 12 days ago · Free 30-question RAG bank promoted in related snippet
- **Pulathota Narasimhulu** — Interview framework. cheat sheet for any task "from a URL shortener to a payment system": requirements→estimates→API (idempotency keys for money writes)→data model→HLD→2 bottleneck deep dives (hot keys, slow writes, failing dependency)→10x/AZ-failure trade-offs; mistakes: designing before clarifying, adding Kafka/Redis/microservices to sound pro
  [Representative post](https://www.linkedin.com/posts/nara-simha-technicallead_good-with-more-details-activity-7534610412869156864-Z2is) · interview · curated · Published 2026-12-04 · Newsletter "30,000+ developers" claim in post
- **Suresh G.** — Real engineering write-ups matched to questions. 9 write-ups: "Design a chat app"→Discord trillions of messages; "Design a payment API"→Stripe idempotency; "stop double charge"→Airbnb; rate limiter→Stripe; Postgres full→Notion sharding; Slack real-time; Figma DB scaling; Uber driver matching→H3; notification→Discord push bursts >1M/min
  [Representative post](https://www.linkedin.com/posts/suresh-g-688608191_every-system-design-interview-question-has-activity-7528089502997913600-ULEx) · interview · curated · 42 days ago
- **Aman Kumar** — 25-question pattern list. storage (URL shortener, KV store, Drive, time-series DB), social (Instagram/Twitter/YouTube/Reddit feed), real-time (WhatsApp, Google Docs), infra (rate limiter, crawler, Kafka-like queue, API gateway), location/commerce (Uber, stock trading)
  [Representative post](https://www.linkedin.com/posts/amanaryan23_systemdesign-microsoft-google-activity-7520329731863449600-T97e) · interview · curated (claims crack 50+ LPA at named cos — unverified) · 63 days ago
- **Kuldeep Tiwari (slug)** — Worked Q&A series. Day 5 scalable counter (likes/views): clarify increments/sec + real-time accuracy, Redis in-memory increments, sharded counters aggregated on read; related days: logging/monitoring (Kafka buffering), WhatsApp, autocomplete (Trie), URL shortener (Base62)
  [Representative post](https://www.linkedin.com/posts/kuldeep-tiwari-854091255_systemdesign-developerjourney-techinterviews-activity-7444993124214665216-ZTqK) · interview · practice · 271 days ago · Daily series claim
- **Abhishek Mogha** — 25 most-asked list. URL shortener, notification fan-out/DLQ, news feed ranking, rate limiter token vs leaky bucket, distributed cache, video transcoding/ABR/CDN, checkout idempotency, chat ordering/offline, ride-hailing geospatial/surge, payments exactly-once/ledger/reconciliation, Drive chunk/dedupe, search inverted index, IoT ingestion, workflow DAG, fraud scoring, sharding/consistent hashing
  [Representative post](https://www.linkedin.com/posts/abhishek-mogha996899_25-most-asked-system-design-interview-questions-activity-7427575739950059520-ujfk) · interview · curated (see duplicate warning) · 319 days ago · Sells guide, "5000+ using it" claim
- **Anurag Rana** — Top-10 with hard numbers + LLD. URL shortener 100M writes/day, no collisions, custom alias/expiry, p99 <50ms global; rate limiter for gateway fronting 500 microservices per-user/IP/endpoint; UPI flow: state model, idempotency, double-entry ledger, EOD reconciliation when bank times out but debit succeeded; LLM inference serving (queueing/batching/GPU scheduling/streaming/KV reuse/cost); food-delivery assignment;…
  [Representative post](https://www.linkedin.com/posts/anuragrana3_systemdesign-interviewprep-softwareengineering-activity-7495026412551221249-UvWE) · interview · curated · 133 days ago
- **Aryan Raskar** — 25 most-asked, quantified variants. URL shortener 1B+ redirects/day, push delivery guarantees, feed celebrity edge case, multi-region cache invalidation, chat ordering/receipts/offline, payments exactly-once, file dedupe/versioning/conflict, search near-real-time indexing, petabyte logging, collaborative editor OT/CRDT, ticket booking anti-double-booking, ad serving sub-100ms bidding/budget pacing, CDN invalidation…
  [Representative post](https://www.linkedin.com/posts/aryan-raskar-077640253_25-most-asked-system-design-interview-questions-activity-7513448418468507648-P4zz) · interview · curated (duplicate-list warning) · 82 days ago · Sells guide (SYS10)
- **Harish Pittu** — GenAI system design. "Design a production-grade RAG system from scratch": clarify docs/volume/latency/accuracy-vs-cost; ingestion extract→chunk 300–400 tokens→embed→Qdrant+metadata; query embed→top-k→threshold→context→LLM→validation; reliability: confidence threshold/refuse, eval; stack FastAPI/Qdrant/Redis/LangSmith/Docker/Azure-AWS
  [Representative post](https://www.linkedin.com/posts/pittuharish_systemdesign-rag-aiengineering-activity-7472166022460936192-WO-V) · interview · curated ("most asked" claim unverified) · 196 days ago
- **Laxman Pratap Singh** — Reported GenAI interview. asked: "design RAG for 10M documents with near-zero hallucinations"; ingestion, scalable indexing, hybrid retrieval, ANN+rerank, source confidence, grounded generation, citations/fallback, continuous eval, caching/cost, observability; honest note near-zero cannot be guaranteed
  [Representative post](https://www.linkedin.com/posts/laxmanpratapsingh_generativeai-rag-llm-activity-7536993292274700288-jVok) · interview · reported (own interview, company unnamed) · 17 days ago
- **Affan A. A. Ahmed (slug)** — RAG architecture/eval. end-to-end RAG + when RAG vs fine-tuning (fresh knowledge/attribution vs behaviour); related: evaluate RAG at retrieval (Recall@K/Precision@K/MRR), generation, end-to-end levels
  [Representative post](https://www.linkedin.com/posts/affan-aa-ahmed_generativeai-llm-rag-activity-7485366842186780672-FyHV) · interview · curated/practice · 160 days ago · "AI Interview Question of the Day" series
- **Manisha Maurya** — Category cheat sheet. video (CDN/ABR/encoding), messaging (WebSockets/queues/receipts/presence/E2E), ride-sharing (geohash/quadtree/matching/GPS), e-commerce, feed, food delivery; don't memorise, learn building blocks
  [Representative post](https://www.linkedin.com/posts/mauryamanisha_systemdesign-techinterviews-softwareengineering-activity-7493306635164213248-ENgr) · interview · curated · 138 days ago
- **Sumit Kumar** — 25-question list. same 25 as Mogha (URL shortener→recommendation); related snippet: rate limiter/chat typing indicator/video/ride-hailing as must-knows
  [Representative post](https://www.linkedin.com/posts/sumit-kumar-0ba08a189_25-most-asked-system-design-interview-questions-activity-7427755276981829633-f3bl) · interview · curated (duplicate-list warning) · 319 days ago · Same guide promotion as Mogha
- **Shalini Goyal** — 10 architectures. URL shortener; WhatsApp delivery/retries/ordering/receipts/offline; Instagram fanout-on-write vs read + ranking; YouTube/Netflix encoding/chunking/CDN; Uber GPS/ETA/geospatial; Google crawler discover→fetch→parse→index+dedupe; patterns: caching/queues/sharding/consistency/fanout/CDN/state machines/observability
  [Representative post](https://www.linkedin.com/posts/goyalshalini_top-10-system-design-architectures-you-must-activity-7419264925996392448--Vkd) · interview · curated · 342 days ago
- **Kamlesh Paliwal** — LLM serving interviews. traffic up, inference slow: continuous batching, KV cache trade-off, TTFT vs TPOT, context reduction, quantisation FP16→INT8/INT4, GPU monitoring; related: admission control (#79), priority scheduling (#81), timeouts/retries (#80), GPU memory pressure (#68, [post](
  [Representative post](https://www.linkedin.com/posts/kamlesh-paliwal-58b200120_agenticai-llm-llminference-activity-7512365146489589760-h_DX) · interview · curated/practice · 85 days ago · AI Interview Series #68–81+ in snippets
- **Alexandre Zajac** — LLM inference cost. continuous vs static batching GPU util, KV/prefix reuse, INT8/FP8 quantisation, speculative decoding, context-aware routing/RadixAttention; claims about Meta/Stripe/Anthropic are author's, unverified
  [Representative post](https://www.linkedin.com/posts/alexandre-zajac_the-5-things-meta-stripe-and-anthropic-activity-7434637254347718656-PfMV) · interview · curated · 300 days ago · "Follow for in-depth system design", cheatsheets in post
- **Ashish Pratap Singh** — Worked URL shortener. POST /shorten + GET /{code} 301, DynamoDB by short_code, Redis atomic INCR counter → Base62; requirements/API/HLD/schema/code generation structure
  [LinkedIn profile](https://www.linkedin.com/company/algomaster-io) · [Representative post](https://www.linkedin.com/posts/ashishps1_how-to-design-url-shortener-in-a-system-design-activity-7467069164763992064-RUNG) · interview · practice · Published 2026-06-01 · AlgoMaster founder per company snippet
- **Saurabh Dashora** — Async messaging interview Q. "How to handle request-response communication with message queues?" correlation ID relating request/response across ephemeral instances; broker-managed reply routing (IBM MQ/RabbitMQ) vs distributed tracking store
  [Representative post](https://www.linkedin.com/posts/saurabh-dashora_if-youre-working-with-message-queues-and-activity-7271775063874383872-jzGb) · interview · curated · Published 2024-12-09 · System Design Codex, 8,200+ readers claim in post

## System Design — study / concept creators (20)

- **Alex Xu (ByteByteGo)** — Visual system design, GenAI/ML design books/courses. Profile snippet: "Follow me for system design & book-writing tips"; articles Dec 2026 on ByteByteGo Live / production AI systems. No individual concept post returned in this search — listed on verified profile only, concepts not attributed beyond snippet
  [LinkedIn profile](https://www.linkedin.com/in/alexxubyte) · study · profile crawled 5 days ago · "1M" shown in profile snippet (followers, truncated); author System Design Interview Vol 1&2 per other posts
- **Neo Kim** — Concept maps, playbook. 99 lines: DNS, REST, indexes, GraphQL overfetching, RBAC, WebRTC, event-driven, reliability targets; related: problem→fix map (CDN/cache/queue/Saga/SQL/NoSQL/shard/LB/redundancy/replication/throttling/autoscaling/WebSockets/idempotency/logging-tracing/search index/async workers/auth/circuit breakers)
  [Representative post](https://www.linkedin.com/posts/nk-systemdesign-one_system-design-in-99-lines-save-now-1-activity-7539321248007245824-uH2r) · study · 11 days ago · Newsletter 200K+ claim in posts; third-party "500K+ engineers" claim in Viktor Debre post
- **Gaurav Sen** — System design + agentic AI design. AI-generated code → ~10x dev activity, pressure on every node; rate limiting/load balancing/message passing as core design; links his course. (Most other hits were learners citing him — not attributed)
  [Representative post](https://www.linkedin.com/feed/update/urn:li:share:7465349286105354240) · study · 215 days ago · InterviewReady; "480K subscribers on system design" claim is in another creator's post, not his
- **Arpit Bhayani** — Failure-first design, AI token budgets. read path vs write path mental model (write: queue/WAL/batching/async; read: CDN/app/query cache, replicas, denormalise/precompute, cursor pagination); related: design for failure, token budgets as system design (context allocation/history summarisation/tiered retrieval), partially synchronous systems/Kafka acks=all
  [Representative post](https://www.linkedin.com/posts/arpitbhayani_one-way-to-avoid-getting-overwhelmed-when-activity-7440252671820963840-16lN) · study · 284 days ago · System-design + Applied AI cohorts in posts
- **Ashish Pratap Singh (overlap)** — 30-concept curriculum. client-server/IP/DNS/proxy/latency/HTTP/APIs/REST/GraphQL/DB/SQL-NoSQL/scaling/LB/indexing/replication/sharding/vertical partitioning/caching/denormalisation/CAP/…/rate limiting/API gateway/idempotency, each linked
  [LinkedIn profile](https://www.linkedin.com/company/algomaster-io) · [Representative post](https://www.linkedin.com/posts/ashishps1_system-design-was-hard-until-i-learned-these-activity-7388786598798135296-6xj4) · study · Published 2025-10-28 · AlgoMaster
- **Saurabh Dashora (overlap)** — API performance, Saga. Saga orchestration vs choreography for cross-service consistency; related: API performance via caching/LB/async/pagination/connection pooling (asked 121+ developers claim)
  [Representative post](https://www.linkedin.com/feed/update/urn:li:activity:7181539183746801665) · study · Published 2024-04-04 · System Design Codex 5,500–8,200+ readers claims
- **Raúl Hugo Cejas** — Caching evolution. DB collapse→Redis→shard keys→consistent hashing (mod-N remaps everything)→replication→multi-region; build each only when scale forces it
  [Representative post](https://www.linkedin.com/posts/raulcejas04_caching-strategies-activity-7429887424123625472-H8tH) · study · Published 2026-02-18
- **Shivaprakash G (slug)** — Sharding/replication/hashing/caching. Day 10 sharding, consistent hashing 1/N remap + vnodes, replication, caching Redis/Memcached strategies
  [Representative post](https://www.linkedin.com/posts/shivaprakash-g-6b4610247_systemdesign-sharding-database-activity-7467239610528493569-tdsF) · study · 210 days ago · Daily concept series
- **Jaswanth Kumar Polisetty (slug)** — Consistent hashing. hash ring clockwise assignment, hotspots from uneven placement, virtual nodes, cache scaling use case
  [Representative post](https://www.linkedin.com/posts/jaswanthkumarpolisetty_systemdesign-distributedsystems-consistenthashing-activity-7442446273334530049-HjNf) · study · 278 days ago · Series #7
- **Vishnu G Prasad** — Consistent/rendezvous hashing. adding cache server night before sale: hit ratio 95%→18% under mod-N; hash ring ~1/N move, vnodes, replicas on ring, rendezvous hashing alternative
  [Representative post](https://www.linkedin.com/posts/vishnugangaprasad_video-17-of-56-in-my-system-design-series-activity-7531559948858699776-iqZZ) · study · UNKNOWN · "Video 17 of 56" series claim
- **Shivam Kumar** — Distributed caching/leader election. distributed caching via consistent hashing, sharding types (range/hash/directory) + shard-key warning, leader election, caching basics
  [Representative post](https://www.linkedin.com/posts/shivammiyy_systemdesign-leaderelection-distributedsystems-activity-7457678059429601281-heyC) · study · 236 days ago · Day-series learning posts
- **Sunny R. Gupta** — Queues/Kafka/RabbitMQ/Pub/Sub. [Article]( — queue (exactly one consumer) vs pub/sub (all subscribers); Kafka partitions/retention/ordering-per-partition/consumer groups; RabbitMQ AMQP; Google Pub/Sub ack persistence
  [Representative post](https://www.linkedin.com/pulse/beyond-basics-queue-implementations-modern-software-sunny-r-gupta-jg8xc) · study · 158 days ago · "System Design for Bunnies" series
- **Visal Chrin** — Kafka semantics. consumer group = queue within group + pub/sub across groups, partitions for parallelism, replication factor, producer acks, ordering only within partition
  [Representative post](https://www.linkedin.com/posts/visal-chrin-9685051a9_kafka-softwareengineering-pubsub-activity-7485722617866309632-uui4) · study · 159 days ago
- **Vaishali Chavan** — Queues/pub-sub/Kafka. direct calls cascade-fail; queue backlog survives consumer crash; pub/sub one event→many reactors, zero publisher change to add subscriber; Kafka retains/replays vs queue deletes
  [Representative post](https://www.linkedin.com/posts/vaishali-chavan-307041244_github-vaishali86csystem-design-activity-7478324025950117888-AYBK) · study · 179 days ago · Day 6 series
- **Muhammad Fahad** — Kafka basics. broker/topic/partition/offset/producer/consumer, topic vs queue persistence, Kafka vs RabbitMQ (log/replay vs routing/task)
  [Representative post](https://www.linkedin.com/posts/muhammad-fahad-36a49378_kafka-backenddevelopment-softwareengineering-activity-7487922908888096768-V8ra) · study · 153 days ago
- **Ajit Samanta** — Event-driven architecture comparison. Kafka append-only log vs RabbitMQ exchange routing vs GCP Pub/Sub push/pull + ack deadlines + at-least-once (exactly-once optional), IAM/global managed
  [Representative post](https://www.linkedin.com/posts/ajit-samanta_systemarchitecture-eventdrivenarchitecture-activity-7418185311953862656-Rjzb) · study · Published 2026-01-17
- **rahulch07 (slug only)** — Masterless DB / coordinator pattern. Cassandra/DynamoDB-style coordinator: any node takes request, hashes key to owner; WAL durability, consistent hashing, Docker multi-node, quorum, conflict detection returning both versions
  [Representative post](https://www.linkedin.com/posts/rahulch07_keyvaluestore-systemdesign-distributedsystems-activity-7484464559576150016--WK1) · study · 162 days ago · Building KV store in Java in public, Parts 0–6
- **Amit Raghuvanshi** — Architecture newsletter. building newsletter from system-design experience; related snippet: database HA and shard distribution breakdown
  [Representative post](https://www.linkedin.com/posts/amit-raghuvanshi-87484976_systemdesign-softwarearchitecture-engineering-activity-7408503251475562497-r_C-) · study · 372 days ago · Architect's Notebook 8,100 subscribers claim
- **Petar Ivanov** — Curating system-design sources. 12 newsletters by skill; ByteByteGo (Alex Xu) for big-tech case studies/visual explainers most weekdays
  [Representative post](https://www.linkedin.com/posts/petarivanovv9_12-engineering-newsletters-sorted-by-the-activity-7525543659321274370-0THq) · study · Published 2026-11-09 · Newsletter round-up author
- **Shivashankar** — Frontend system design. autocomplete: debounce 200–300ms, race conditions (AbortController/request IDs, never let stale overwrite), client cache, minimal state, keyboard/ARIA combobox, error/observability; related: infinite feed (cursor pagination, IntersectionObserver, scroll restoration, dedupe), real-time chat UI
  [Representative post](https://www.linkedin.com/posts/shivashankar08_frontendsystemdesign-systemdesign-frontenddeveloper-activity-7487484478743814145-cB_f) · study · 154 days ago · Frontend System Design series Parts 2–4

## LLM evaluation creators — Dec 2026 eval sweep (7)

- **Nidhi Tripathi** — Three-layer GenAI evaluation — deterministic gates, semantic similarity and human-validated LLM-as-judge; RAG-triangle metric-to-fix mapping.
  [Representative post](https://www.linkedin.com/posts/nidhitripathi-aiops_genai-isnt-constrained-by-modelsits-constrained-activity-7483436967523938306-d_PD) · study · practice-style
- **Lokendra Rajput** — Production RAG evaluation blueprint — context recall/precision, faithfulness, claim decomposition, G-Eval, ARES/PPI confidence bounds, latency economics and drift.
  [Representative post](https://www.linkedin.com/posts/lokendra-rajput-519a371b3_the-rag-evaluation-blueprint-moving-beyond-activity-7503777628831723521-wUig) · study · practice-style
- **Shreyansh Sharma** — Tiered CI eval pipeline for agentic systems — schema/retrieval checks, mocked-tool gates, trajectory eval with variance thresholds, security scanning, human approval.
  [Representative post](https://www.linkedin.com/posts/sharma-shreyansh_aitesting-agenticai-llmevaluation-activity-7455116523515564032-003D) · study · practice-style
- **Kehinde Ogunlowo** — Eval gates that block merges — baseline + threshold + non-zero exit, paired McNemar testing, suite digests, mutation meta-gates, flaky-vs-regression separation.
  [Representative post](https://www.linkedin.com/posts/kehinde-ogunlowo_llmops-aievaluation-llmevals-activity-7514634100801015808-TP1-) · study · practice-style
- **Shubham Darokar** — Trustworthy LLM judge design — pairwise judging, explicit rubrics, multi-family judge jury, disagreement routing, cost-tiered escalation and verdict caching.
  [Representative post](https://www.linkedin.com/posts/shubhamdarokar_generativeai-llm-agenticai-activity-7479386814219481089-p5FS) · study · practice-style
- **Nicolas Piperno** — Human approval queues degrade into rubber-stamping — pointwise judgement weakness, comparison-based review design, deterministic checks.
  [Representative post](https://www.linkedin.com/pulse/human-approval-gate-ai-oversight-nicolas-piperno-nbjic) · study · practice-style
- **Vikram Khatri** — Proving agents are safe in regulated settings — hierarchical scoring, risk-calibrated judge thresholds, red-teaming, chaos/fault injection, drift detection.
  [Representative post](https://www.linkedin.com/pulse/proving-evals-chaos-red-teaming-regulated-ai-agents-vikram-khatri-3lgqc) · study · practice-style
