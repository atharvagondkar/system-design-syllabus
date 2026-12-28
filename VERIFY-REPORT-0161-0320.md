# Verify report — system-design-syllabus files 0161–0320

Date: 2026-12-26 (Asia/Kolkata). Scope: `content/0161-*.md` … `content/0320-*.md` (160 pages, groups 7–16).

## Diagrams

- Added a topic-specific ASCII diagram to **every** page in range (160/160), as a
  `## Diagram` section with a fenced code block, inserted after Intuition
  (before "How it works / Formal theory"; before "Quantified model solution"
  on 0319/0320, which use the case-playbook structure).
- Diagrams are pure ASCII, ≤78 columns, 3–6 lines each, showing the page's
  core flow/components and its key quantity or trade-off.
- Verified programmatically: exactly one `## Diagram` per file, balanced code
  fences, ASCII-only diagram bodies, no line >78 chars.
- Site rebuilt: `python3 build_site.py --clean` → 478 pages; all 160 built
  HTML pages in range contain the Diagram heading.
- Note: `docs/` is a stale pre-existing copy and was **not** updated (other
  ranges may be in flight); `_site/` is current. Sync `docs/` at publish time.

## Fact-check method

- Structural audit: front-matter `order` matches filename number on all 160;
  section structure uniform (140 standard, 18 with Operational notes,
  2 case-playbook); every page labels its worked example hypothetical.
- Claims scan: extracted all sentences with percentages, absolutes
  (always/never/guarantee), years, standards and nines outside worked
  examples (769 lines) and reviewed them.
- Arithmetic scan: extracted all worked-example/formula sentences containing
  explicit computation (510 lines) and re-derived them (lag/drain times,
  storage/tiering costs, HLL/Bloom error, availability products, downtime
  per nine, burn rates, sample-size formula, shuffle-sharding combinations,
  KV-cache bytes/token, speculative-decoding expectation, fan-out volumes…).
- Named-product/standard spot checks: S3 object/part limits and 11-nines
  durability, EBS gp3/io2 IOPS, APNs/FCM collapse/TTL/410 behaviour, geohash
  cell sizes, H3 resolution areas/edge lengths, OWASP Argon2id floor,
  GDPR 72-hour breach notice and Article 17, PCI DSS 4.0 script-integrity
  requirements, Web Vitals p75 thresholds, Google SRE burn-rate table,
  Orca/continuous batching, PagedAttention waste figures.
- This was a claims/arithmetic/consistency review, not a line-by-line
  re-derivation of every prose sentence; judgement calls (typical latencies,
  price shapes, rule-of-thumb percentages) were checked for plausibility and
  internal consistency, and are mostly already labelled hypothetical/typical.

## Corrections made (5)

1. **0279 Deduplication in analytics pipelines** — HyperLogLog size stated as
   ~1.5 KB at ~0.8% error; 0.8% error needs 16,384 registers ≈ 12 KB
   (as correctly stated on 0186). Fixed to ~12 KB with register count.
2. **0316 Failure-drill routine** — "3 retries at 3 layers = up to 27x" is
   wrong (27 = 3 attempts/layer); 3 retries = 4 attempts/layer → (1+3)^3 =
   64x, matching 0201. Fixed.
3. **0201 Cascading failures** — cheat sheet "3×3×3 layers ≈ up to 27–64×"
   was ambiguous/wrong; clarified to (1+3)^3 = up to 64×.
4. **0242 Alerting** — budget-consumed formula "0.8% × (10 min / 43,200 min)"
   was dimensionally wrong; correct is burn 16 × 10/43,200 ≈ 0.4% of budget.
   Fixed (conclusion unchanged).
5. **0168 Blob metadata / tiering** — tier bands as worded overlapped
   (>90 days 50% and >1 year 35% plus 15% hot = 100%); clarified the IA band
   is the disjoint 90-day–1-year band so the percentages sum correctly.

## Checked and left unchanged (examples)

- 0197 error-budget worked example: 120k failures vs 100k budget is
  internally consistent given the stated 100M requests/30 days (peak rate
  during the incident is far above the monthly average, unstated but valid).
- 0236 PCI SAQ A wording is already hedged ("SAQ A-ish", "validate SAQ type
  with your acquirer/QSA").
- 0214/0197 downtime-per-nine figures, 0227 base-rate precision (~9%),
  0247/0286 sample-size maths, 0265 C(100,4)≈3.9M, 0289 KV ≈0.31 MB/token
  for 70B GQA, 0291 E[tokens/round] formula — all re-derived correct.
- Hypothetical prices/latencies are labelled as such in the pages; no
  unlabelled invented benchmarks found in range.

## Result

160/160 pages diagrammed, fact-check complete with 5 corrections applied,
site builds clean (478 pages). Backup of pre-edit content was taken at
`/tmp/sd-backup-0161-0320/` (ephemeral; this report is the preserved record).
