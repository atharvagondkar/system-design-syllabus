#!/usr/bin/env python3
"""Static site builder: content/*.md -> _site/ with sidebar, TOC, Ctrl+K search.
No external dependencies. Run: python3 build_site.py [--clean]"""
import html, json, os, re, shutil, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
CONTENT = os.path.join(ROOT, "content")
OUT = os.path.join(ROOT, "_site")
META = json.load(open(os.path.join(ROOT, "site.json")))

def esc(s): return html.escape(s, quote=False)

def inline(s):
    s = esc(s)
    s = re.sub(r"`([^`]+)`", r"<code>\1</code>", s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', s)
    return s

def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "section"

def md_to_html(md):
    lines, out, toc, i = md.split("\n"), [], [], 0
    in_list, in_code, code_buf = None, False, []
    def close_list():
        nonlocal in_list
        if in_list: out.append(f"</{in_list}>"); in_list = None
    while i < len(lines):
        line = lines[i]
        if line.strip().startswith("```"):
            if in_code:
                out.append("<pre><code>" + esc("\n".join(code_buf)) + "</code></pre>")
                code_buf, in_code = [], False
            else:
                close_list(); in_code = True
            i += 1; continue
        if in_code:
            code_buf.append(line); i += 1; continue
        if re.match(r"^\|.*\|\s*$", line) and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|\s*$", lines[i+1]):
            close_list()
            cells = lambda r: [c.strip() for c in r.strip().strip("|").split("|")]
            out.append("<div class='table-wrap'><table><thead><tr>" +
                       "".join(f"<th>{inline(c)}</th>" for c in cells(line)) + "</tr></thead><tbody>")
            i += 2
            while i < len(lines) and re.match(r"^\|.*\|\s*$", lines[i]):
                out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells(lines[i])) + "</tr>"); i += 1
            out.append("</tbody></table></div>"); continue
        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            close_list(); lvl, text = len(m.group(1)), m.group(2).strip()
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
            close_list(); out.append(f"<blockquote>{inline(line.strip().lstrip('>').strip())}</blockquote>"); i += 1; continue
        if not line.strip():
            close_list(); i += 1; continue
        close_list(); out.append(f"<p>{inline(line.strip())}</p>"); i += 1
    close_list()
    if in_code: out.append("<pre><code>" + esc("\n".join(code_buf)) + "</code></pre>")
    return "\n".join(out), toc

def parse_front(md):
    meta = {}
    if md.startswith("---\n"):
        end = md.find("\n---", 4)
        if end > 0:
            for ln in md[4:end].split("\n"):
                if ":" in ln:
                    k, v = ln.split(":", 1); meta[k.strip()] = v.strip()
            md = md[end+4:].lstrip("\n")
    return meta, md

def collect():
    pages = []
    for dirpath, _, files in os.walk(CONTENT):
        for f in sorted(files):
            if not f.endswith(".md"): continue
            path = os.path.join(dirpath, f)
            rel = os.path.relpath(path, CONTENT)
            meta, body = parse_front(open(path, encoding="utf-8").read())
            url = rel[:-3] + ".html"
            pages.append({"meta": meta, "body": body, "url": url,
                          "group": meta.get("group", "Pages"),
                          "order": int(meta.get("order", "9999")),
                          "title": meta.get("title", f[:-3])})
    pages.sort(key=lambda p: (p["group"], p["order"], p["title"]))
    return pages

def sidebar(pages, current_url, prefix):
    groups = {}
    for p in pages: groups.setdefault(p["group"], []).append(p)
    out = []
    for g, items in groups.items():
        open_attr = " open" if any(p["url"] == current_url for p in items) else ""
        out.append(f"<details class='nav-group'{open_attr}><summary>{esc(g)}<span class='count'>{len(items)}</span></summary><ul>")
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
    prev = pages[idx-1] if idx > 0 else None
    nxt = pages[idx+1] if idx + 1 < len(pages) else None
    pager = "<nav class='pager'>"
    if prev: pager += f"<a href='{prefix}{prev['url']}'>&larr; {esc(prev['title'])}</a>"
    if nxt: pager += f"<a class='next' href='{prefix}{nxt['url']}'>{esc(nxt['title'])} &rarr;</a>"
    pager += "</nav>"
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(page['title'])} · {esc(META['title'])}</title>
<meta name="description" content="{esc(META.get('description',''))}">
<link rel="stylesheet" href="{prefix}assets/style.css">
<script>try{{document.documentElement.dataset.theme=localStorage.getItem('theme')||'dark'}}catch(e){{}}</script>
</head><body data-prefix="{prefix}">
<header class="topbar">
<button id="menuBtn" aria-label="Menu">&#9776;</button>
<a class="brand" href="{prefix}index.html">{esc(META['title'])}</a>
<button id="searchBtn">Search <kbd>Ctrl K</kbd></button>
<button id="themeBtn" aria-label="Toggle theme">&#9789;</button>
</header>
<div class="layout">
<aside id="sidebar"><nav>{sidebar(pages, page['url'], prefix)}</nav>
<div class="side-foot"><button id="expandAll">Expand all</button><button id="collapseAll">Collapse all</button></div>
</aside>
<main><article>{body_html}</article>{pager}
<footer>{esc(META.get('footer',''))}</footer></main>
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
              "text": re.sub(r"\s+", " ", re.sub(r"[#>*`|-]", " ", p["body"]))[:4000]} for p in pages]
    json.dump(index, open(os.path.join(OUT, "search-index.json"), "w"))
    print(f"Built {len(pages)} pages -> {OUT}")

if __name__ == "__main__": main()
