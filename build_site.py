#!/usr/bin/env python3
"""Static site builder: content/*.md -> _site/ with sidebar, TOC, Ctrl+K search,
KaTeX maths (inline $...$ / \\(...\\), display $$...$$ / \\[...\\]) and
ASCII-diagram -> inline-SVG conversion. No external dependencies.
Run: python3 build_site.py [--clean]"""
import html, json, os, re, shutil, sys, textwrap

ROOT = os.path.dirname(os.path.abspath(__file__))
CONTENT = os.path.join(ROOT, "content")
OUT = os.path.join(ROOT, "_site")
META = json.load(open(os.path.join(ROOT, "site.json")))

# Cross-site navigation: every site home page, on every home page (static)
# and in the sidebar of every page (static here, JS-injected by app.js on
# pages built before this nav existed).
CROSS_SITES = [
    ("AI PM Syllabus", "https://atharvagondkar.github.io/ai-pm-syllabus/"),
    ("AI Engineering Syllabus", "https://atharvagondkar.github.io/ai-engineering-syllabus/"),
    ("System Design Syllabus", "https://atharvagondkar.github.io/system-design-syllabus/"),
    ("AI PM Case Studies", "https://atharvagondkar.github.io/ai-pm-case-studies/"),
    ("PM Case Studies", "https://atharvagondkar.github.io/pm-case-studies/"),
    ("AI Engineering Case Studies", "https://atharvagondkar.github.io/ai-engineering-case-studies/"),
    ("System Design Case Studies", "https://atharvagondkar.github.io/system-design-case-studies/"),
    ("AI Interview Questions", "https://atharvagondkar.github.io/ai-interview-questions/"),
    ("LinkedIn Creators", "https://atharvagondkar.github.io/ai-interview-questions/creators-directory.html"),
]

def cross_nav(cls):
    links = []
    for name, url in CROSS_SITES:
        cur = ' class="current" aria-current="page"' if name == META.get("title") else ""
        links.append(f'<a{cur} href="{url}">{esc(name)}</a>')
    return (f'<nav class="{cls}" aria-label="All study sites">'
            f'<div class="site-nav-title">All study sites</div>'
            f'<div class="site-nav-links">{"".join(links)}</div></nav>')


def esc(s): return html.escape(s, quote=False)

def fix_tex(s):
    # Repair double-escaped LaTeX (\\times, \\%, \\approx ...) authored in content.
    s = re.sub(r"\\\\(?=[a-zA-Z%])", r"\\", s)
    return s.strip()

def _looks_like_prose(span):
    # Currency guard: "$5 and $10" must not become maths. Real maths with
    # several words almost always carries an operator or a TeX command.
    if "\\" in span:
        return False
    if re.search(r"\b(and|or|the|to|per|for|with|from|about|roughly|versus|vs)\b", span):
        return True
    if "\\" in span:
        return False
    if re.search(r"\b(and|or|the|to|per|for|with|from|about|roughly|versus|vs)\b", span):
        return True
    words = span.split()
    return len(words) > 3 and not re.search(r"[\^_=+<>]", span)

def inline(s):
    tokens = []
    def stash(rendered):
        tokens.append(rendered)
        return "\x00%d\x00" % (len(tokens) - 1)
    # 1. code spans first: their contents are literal
    s = re.sub(r"`([^`]+)`", lambda m: stash("<code>" + esc(m.group(1)) + "</code>"), s)
    # 2. display maths $$...$$ inside a line
    s = re.sub(r"\$\$(.+?)\$\$",
               lambda m: stash('<span class="math-display">\\[' + esc(fix_tex(m.group(1))) + '\\]</span>'), s)
    # 3. \(...\) authored directly
    s = re.sub(r"\\\((.+?)\\\)",
               lambda m: stash('\\(' + esc(fix_tex(m.group(1))) + '\\)'), s)
    # 4. inline maths $...$ (not escaped \$, no newline, currency-guarded)
    def _math(m):
        span = m.group(1)
        if _looks_like_prose(span):
            return m.group(0)
        return stash('\\(' + esc(fix_tex(span)) + '\\)')
    s = re.sub(r"(?<!\\)\$([^$\n]+?)(?<!\\)\$", _math, s)
    s = s.replace("\\$", "$")
    # 5. escape, then emphasis/links on the remaining prose
    s = esc(s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)",
               lambda m: '<a href="%s">%s</a>' % (m.group(2).replace('"', "%22"), m.group(1)), s)
    # autolink bare URLs (e.g. plain-text Sources lists), not inside href=""
    s = re.sub(r'(?<!href=")(?<!>)(https://[^\s<\)\]]+)',
               lambda m: '<a href="%s">%s</a>' % (m.group(1).rstrip(".,;"), m.group(1).rstrip(".,;"))
               + m.group(1)[len(m.group(1).rstrip(".,;")):], s)
    # 6. restore protected tokens
    s = re.sub(r"\x00(\d+)\x00", lambda m: tokens[int(m.group(1))], s)
    return s

def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "section"

# ---------- ASCII diagram -> SVG ----------
def _diagram_rows(src):
    """Extract node rows from an ASCII diagram. Returns list of rows,
    each row a list of node labels joined by arrows."""
    lines = [ln.rstrip() for ln in src.split("\n")]
    boxed = []
    for ln in lines:
        m = re.match(r"^\s*\|(.+)\|\s*$", ln)
        if m and m.group(1).strip() and set(m.group(1)) - set("-+| "):
            boxed.append(m.group(1).strip())
    if len(boxed) >= 2:
        return [[b] for b in boxed]
    rows = []
    for ln in lines:
        if not ln.strip() or re.match(r"^[\s+\-|^v<>_=]+$", ln):
            continue
        parts = re.split(r"\s*(?:-{1,2}>|-->|->|=>|\+--|-{3,})\s*", ln)
        nodes = []
        for p in parts:
            p = p.strip(" \t+|^-")
            p = re.sub(r"\s+", " ", p)
            if p and set(p) - set("-+| "):
                nodes.append(p)
        if nodes:
            rows.append(nodes)
    return rows

def diagram_svg(src, title="Diagram"):
    rows = _diagram_rows(src)
    if not rows:
        return None
    W, pad, gap_x, gap_y, arrow = 860, 14, 34, 30, 22
    # wrap each node to fit its column
    laid, y = [], pad
    for row in rows:
        n = len(row)
        col_w = (W - 2 * pad - (n - 1) * (gap_x + arrow)) / n
        cells, row_h = [], 0
        for label in row:
            chars = max(10, int(col_w / 7.4))
            wrapped = textwrap.wrap(label, chars) or [label]
            h = max(40, 16 + 17 * len(wrapped))
            cells.append((wrapped, col_w, h))
            row_h = max(row_h, h)
        laid.append((cells, y, row_h))
        y += row_h + gap_y + 14
    H = y - gap_y - 14 + pad
    out = ['<figure class="diagram"><svg viewBox="0 0 %d %d" role="img" '
           'aria-label="%s" xmlns="http://www.w3.org/2000/svg">' % (W, H, esc(title))]
    out.append('<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" '
               'markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
               '<path d="M0,0 L10,5 L0,10 z" class="dg-arrowhead"/></marker></defs>')
    for ri, (cells, ry, row_h) in enumerate(laid):
        x = pad
        for ci, (wrapped, col_w, h) in enumerate(cells):
            cy = ry + (row_h - h) / 2
            out.append('<rect class="dg-node" x="%.0f" y="%.0f" width="%.0f" height="%.0f" rx="10"/>'
                       % (x, cy, col_w, h))
            ty = cy + h / 2 - (len(wrapped) - 1) * 8.5 + 4.5
            for wln in wrapped:
                out.append('<text class="dg-text" x="%.0f" y="%.0f" text-anchor="middle">%s</text>'
                           % (x + col_w / 2, ty, esc(wln)))
                ty += 17
            if ci + 1 < len(cells):
                ax = x + col_w + 4
                out.append('<line class="dg-arrow" x1="%.0f" y1="%.0f" x2="%.0f" y2="%.0f" marker-end="url(#ah)"/>'
                           % (ax, ry + row_h / 2, ax + gap_x + arrow - 8, ry + row_h / 2))
            x += col_w + gap_x + arrow
        if ri + 1 < len(laid):
            out.append('<line class="dg-arrow" x1="%d" y1="%.0f" x2="%d" y2="%.0f" marker-end="url(#ah)"/>'
                       % (W // 2, ry + row_h + 4, W // 2, ry + row_h + gap_y + 8))
    out.append("</svg>")
    out.append('<details class="diagram-src"><summary>Text version</summary><pre><code>'
               + esc(src.strip()) + "</code></pre></details></figure>")
    return "\n".join(out)

def md_to_html(md):
    lines, out, toc, i = md.split("\n"), [], [], 0
    in_list, in_code, code_buf, code_lang, last_heading = None, False, [], "", ""
    def close_list():
        nonlocal in_list
        if in_list: out.append(f"</{in_list}>"); in_list = None
    while i < len(lines):
        line = lines[i]
        if in_code:
            if line.strip().startswith("```"):
                src = "\n".join(code_buf)
                is_diagram = (code_lang in ("text", "") and
                              ("diagram" in last_heading.lower() or
                               ("->" in src and "|" in src) or
                               re.search(r"^\s*\+[-+]+\+\s*$", src, re.M)))
                svg = diagram_svg(src, last_heading or "Diagram") if is_diagram else None
                out.append(svg if svg else "<pre><code>" + esc(src) + "</code></pre>")
                code_buf, in_code, code_lang = [], False, ""
            else:
                code_buf.append(line)
            i += 1; continue
        if line.strip().startswith("<svg") or line.strip().startswith("<figure") \
                or line.strip().startswith('<div class="diagram'):
            close_list(); buf = [line]
            while i + 1 < len(lines) and "</svg>" not in lines[i] and "</figure>" not in lines[i]:
                i += 1; buf.append(lines[i])
            out.append("\n".join(buf)); i += 1; continue
        if line.strip() == "$$":
            close_list(); buf = []; i += 1
            while i < len(lines) and lines[i].strip() != "$$":
                buf.append(lines[i]); i += 1
            out.append('<div class="math-display">\\[' + esc(fix_tex("\n".join(buf))) + '\\]</div>')
            i += 1; continue
        if line.strip().startswith("$$") and line.strip().endswith("$$") and len(line.strip()) > 4:
            close_list()
            out.append('<div class="math-display">\\[' + esc(fix_tex(line.strip()[2:-2])) + '\\]</div>')
            i += 1; continue
        if line.strip().startswith("\\[") and line.strip().endswith("\\]"):
            close_list()
            out.append('<div class="math-display">\\[' + esc(fix_tex(line.strip()[2:-2])) + '\\]</div>')
            i += 1; continue
        if line.strip().startswith("```"):
            close_list(); in_code = True
            code_lang = line.strip()[3:].strip().lower()
            i += 1; continue
        if re.match(r"^\|.*\|\s*$", line) and i + 1 < len(lines) \
                and re.match(r"^\|[\s:|-]+\|\s*$", lines[i + 1]):
            close_list()
            cells = lambda r: [c.strip() for c in r.strip().strip("|").split("|")]
            out.append("<div class='table-wrap'><table><thead><tr>" +
                       "".join(f"<th>{inline(c)}</th>" for c in cells(line)) + "</tr></thead><tbody>")
            i += 2
            while i < len(lines) and re.match(r"^\|.*\|\s*$", lines[i]):
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells(lines[i])) + "</tr>")
                i += 1
            out.append("</tbody></table></div>"); continue
        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            close_list(); lvl, text = len(m.group(1)), m.group(2).strip()
            last_heading = text
            sid = slugify(text)
            if lvl in (2, 3): toc.append((lvl, text, sid))
            out.append(f'<h{lvl} id="{sid}">{inline(text)}</h{lvl}>'); i += 1; continue
        if re.match(r"^\s*---+\s*$", line):
            close_list(); out.append("<hr>"); i += 1; continue
        m = re.match(r"^\s*[-*]\s+(.*)", line)
        if m:
            if in_list != "ul": close_list(); out.append("<ul>"); in_list = "ul"
            out.append(f"<li>{inline(m.group(1))}</li>"); i += 1; continue
        m = re.match(r"^\s*\d+[.)]\s+(.*)", line)
        if m:
            if in_list != "ol": close_list(); out.append("<ol>"); in_list = "ol"
            out.append(f"<li>{inline(m.group(1))}</li>"); i += 1; continue
        if line.strip().startswith(">"):
            close_list()
            out.append(f"<blockquote>{inline(line.strip().lstrip('>').strip())}</blockquote>")
            i += 1; continue
        if not line.strip():
            close_list(); i += 1; continue
        close_list(); out.append(f"<p>{inline(line.strip())}</p>"); i += 1
    close_list()
    if in_code:
        out.append("<pre><code>" + esc("\n".join(code_buf)) + "</code></pre>")
    return "\n".join(out), toc

def parse_front(md):
    meta = {}
    if md.startswith("---\n"):
        end = md.find("\n---", 4)
        if end > 0:
            for ln in md[4:end].split("\n"):
                if ":" in ln:
                    k, v = ln.split(":", 1); meta[k.strip()] = v.strip()
            md = md[end + 4:].lstrip("\n")
    return meta, md

def collect():
    pages = []
    for dirpath, _, files in os.walk(CONTENT):
        for f in sorted(files):
            if not f.endswith(".md"): continue
            path = os.path.join(dirpath, f)
            rel = os.path.relpath(path, CONTENT)
            meta, body = parse_front(open(path, encoding="utf-8").read())
            pages.append({"meta": meta, "body": body, "url": rel[:-3] + ".html",
                          "group": meta.get("group", "Pages"),
                          "order": float(meta.get("order", "9999")),
                          "title": meta.get("title", f[:-3])})
    pages.sort(key=lambda p: (p["group"], p["order"], p["title"]))
    return pages

def sidebar(pages, current_url, prefix):
    groups = {}
    for p in pages: groups.setdefault(p["group"], []).append(p)
    out = []
    for g, items in groups.items():
        open_attr = " open" if any(p["url"] == current_url for p in items) else ""
        out.append(f"<details class='nav-group'{open_attr}><summary>{esc(g)}"
                   f"<span class='count'>{len(items)}</span></summary><ul>")
        for p in items:
            cls = " class='active'" if p["url"] == current_url else ""
            out.append(f"<li><a{cls} href='{prefix}{p['url']}'>{esc(p['title'])}</a></li>")
        out.append("</ul></details>")
    return "\n".join(out)

def render(page, pages):
    depth = page["url"].count("/")
    prefix = "../" * depth
    body_html, toc = md_to_html(page["body"])
    toc_html = "".join(f"<a class='toc-{lvl}' href='#{sid}'>{esc(t)}</a>" for lvl, t, sid in toc)
    idx = pages.index(page)
    prev = pages[idx - 1] if idx > 0 else None
    nxt = pages[idx + 1] if idx + 1 < len(pages) else None
    pager = "<nav class='pager'>"
    if prev: pager += f"<a href='{prefix}{prev['url']}'>&larr; {esc(prev['title'])}</a>"
    if nxt: pager += f"<a class='next' href='{prefix}{nxt['url']}'>{esc(nxt['title'])} &rarr;</a>"
    pager += "</nav>"
    words = len(re.sub(r"<[^>]+>", " ", page["body"]).split())
    home_nav = cross_nav("site-nav site-nav-home") if page["url"] == "index.html" else ""
    meta_line = (f"<div class='page-meta'>{esc(page['group'])} · {words:,} words · "
                 f"~{max(1, round(words / 200))} min read</div>") if page["url"] != "index.html" else ""
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(page['title'])} · {esc(META['title'])}</title>
<meta name="description" content="{esc(META.get('description', ''))}">
<link rel="stylesheet" href="{prefix}assets/style.css">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>
<script>try{{document.documentElement.dataset.theme=localStorage.getItem('theme')||'dark'}}catch(e){{}}</script>
</head><body data-prefix="{prefix}">
<header class="topbar">
<button id="menuBtn" aria-label="Menu">&#9776;</button>
<a class="brand" href="{prefix}index.html">{esc(META['title'])}</a>
<button id="searchBtn">Search <kbd>Ctrl K</kbd></button>
<button id="themeBtn" aria-label="Toggle theme">&#9789;</button>
</header>
<div class="layout">
<aside id="sidebar">{cross_nav('site-nav site-nav-side')}<nav>{sidebar(pages, page['url'], prefix)}</nav>
<div class="side-foot"><button id="expandAll">Expand all</button><button id="collapseAll">Collapse all</button></div>
</aside>
<main><div id="progress"></div><nav class="crumbs"><a href="{prefix}index.html">Home</a> &rsaquo; {esc(page['group'])} &rsaquo; <span>{esc(page['title'])}</span></nav>{meta_line}{home_nav}<article>{body_html}</article>{pager}
<footer>{esc(META.get('footer', ''))}</footer></main>
<aside id="toc"><div class="toc-title">On this page</div>{toc_html}</aside>
</div>
<div id="searchOverlay" hidden><div class="search-box">
<input id="searchInput" type="text" placeholder="Search every page..." autocomplete="off">
<div id="searchResults"></div></div></div>
<div id="selToolbar" hidden><button data-act="copy">Copy</button><button data-act="chatgpt">ChatGPT</button><button data-act="claude">Claude</button></div>
<script src="{prefix}assets/app.js"></script>
</body></html>"""

def main():
    if "--clean" in sys.argv and os.path.isdir(OUT): shutil.rmtree(OUT)
    os.makedirs(OUT, exist_ok=True)
    pages = collect()
    for p in pages:
        dest = os.path.join(OUT, p["url"])
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        open(dest, "w", encoding="utf-8").write(render(p, pages))
    shutil.copytree(os.path.join(ROOT, "assets"), os.path.join(OUT, "assets"), dirs_exist_ok=True)
    index = [{"title": p["title"], "group": p["group"], "url": p["url"],
              "text": re.sub(r"\s+", " ", re.sub(r"[#>*`|$\\-]", " ",
                      re.sub(r"<svg.*?</svg>", " ", p["body"], flags=re.S)))[:4000]}
             for p in pages]
    json.dump(index, open(os.path.join(OUT, "search-index.json"), "w"))
    print(f"Built {len(pages)} pages -> {OUT}")

if __name__ == "__main__": main()
