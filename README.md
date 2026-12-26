# System Design Syllabus

System design syllabus: distributed systems, data, reliability, AI systems design (MCP/A2A, multi-agent, RAG, evals, serving) and cloud architecture.

Live site (once GitHub Pages is enabled): https://atharvagondkar.github.io/system-design-syllabus/

## Build locally

```bash
python3 build_site.py --clean
python3 -m http.server -d _site 8080
```

No dependencies. Content lives in `content/*.md` (front matter: title, group, order).

## Publishing

`.github/workflows/pages.yml` builds and deploys on push to `main`.
One-time setup: **Settings → Pages → Source: GitHub Actions**, then re-run the workflow.
