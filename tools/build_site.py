#!/usr/bin/env python3
"""Build a static GitHub Pages site into docs/ from the GitBook markdown at the repo root.

Reads root-level markdown and assets from assets/ or GitBook's .gitbook/assets/ folder.
Usage: python3 tools/build_site.py [REPO_DIR]  (defaults to the repo root above tools/)
"""
import html
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

repo = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent).resolve()
docs = repo / "docs"
assets_out = docs / "assets"
lessons_out = docs / "lessons"
assets_in = repo / "assets"

# Rebuild docs/ from scratch so it only ever holds generated output.
if docs.exists():
    shutil.rmtree(docs)
assets_out.mkdir(parents=True)
lessons_out.mkdir(parents=True)
(docs / ".nojekyll").write_text("")


THEME_BAR = """<nav class="themes" aria-label="Reading theme">
<button type="button" data-theme="">Paper</button>
<button type="button" data-theme="sepia">Sepia</button>
<button type="button" data-theme="night">Night</button>
</nav>
<script>
(function(){
  var b=document.body, saved=null;
  try{saved=localStorage.getItem("reading-theme");}catch(e){}
  if(saved){b.className=saved;}
  document.querySelectorAll(".themes button").forEach(function(btn){
    btn.addEventListener("click",function(){
      b.className=btn.dataset.theme;
      try{localStorage.setItem("reading-theme",btn.dataset.theme);}catch(e){}
    });
  });
})();
</script>"""


def slug(name: str) -> str:
    stem, dot, ext = name.rpartition(".")
    base = stem if dot else name
    base = re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-").lower()
    return f"{base}.{ext.lower()}" if dot else base


# Copy assets with web-safe names and remember their source paths.
asset_map = {}
asset_hashes = {}
asset_sources = (
    ("assets", assets_in),
    (".gitbook/assets", repo / ".gitbook" / "assets"),
)
for source_prefix, source_dir in asset_sources:
    if not source_dir.is_dir():
        continue
    for f in sorted(source_dir.iterdir()):
        if not f.is_file():
            continue
        source_key = f"{source_prefix}/{f.name}"
        digest = hashlib.sha256(f.read_bytes()).hexdigest()
        new = slug(f.name)
        if new in asset_hashes:
            if asset_hashes[new] == digest:
                asset_map[source_key] = new
                continue
            new = slug(f"gitbook-{f.name}")
            if new in asset_hashes and asset_hashes[new] != digest:
                new = slug(f"gitbook-{digest[:8]}-{f.name}")
        shutil.copy2(f, assets_out / new)
        asset_hashes[new] = digest
        asset_map[source_key] = new

pdf_assets = {}
for source_path, new in sorted(asset_map.items()):
    if new.endswith(".pdf"):
        pdf_assets.setdefault(new, Path(source_path).name)

READER_TEMPLATE = (Path(__file__).resolve().parent / "reader_template.html").read_text(encoding="utf-8")

# Order pages as listed in SUMMARY.md.
summary = (repo / "SUMMARY.md").read_text(encoding="utf-8")
entries = re.findall(r"\* \[(.+?)\]\((.+?\.md)\)", summary)

# Any other root-level lesson file is added automatically, after the listed
# ones, in file name order. Its title is its first "# " heading.
def first_heading(text):
    text = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S)
    m = re.search(r"^# (.+)$", text, flags=re.M)
    return m.group(1).strip() if m else None

listed = {md for _, md in entries}
extra = sorted(
    p.name for p in repo.glob("*.md")
    if p.name not in listed and p.name not in ("README.md", "SUMMARY.md")
)
for name in extra:
    text = (repo / name).read_text(encoding="utf-8")
    entries.append((first_heading(text) or name[:-3].strip("."), name))

pages = []
for title, md_name in entries:
    md_path = repo / md_name
    text = md_path.read_text(encoding="utf-8")
    # Strip YAML front matter.
    text = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S)

    body = subprocess.run(
        ["pandoc", "-f", "markdown", "-t", "html5", "--wrap=none"],
        input=text, capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout

    # Point local image and PDF links at the copied assets in docs/.
    def fix_asset_reference(m):
        attribute = m.group(1)
        source_path = unquote(m.group(2))
        if source_path.startswith("./"):
            source_path = source_path[2:]
        if source_path.startswith("/"):
            source_path = source_path[1:]
        return f'{attribute}="../assets/{asset_map[source_path]}"'

    body = re.sub(
        r'\b(src|href)="((?:\./|/)?(?:assets|\.gitbook/assets)/[^"]+)"',
        fix_asset_reference,
        body,
    )

    out_name = slug(md_name[: -len(".md")].strip(".")) + ".html"
    pages.append((title, out_name, md_name))

    reader = READER_TEMPLATE.replace("__TITLE__", html.escape(title)).replace("__HOME__", "../index.html").replace("__BODY__", body)
    (lessons_out / out_name).write_text(reader, encoding="utf-8")

# Index page.
items = []
for title, out_name, _ in pages:
    items.append(f'<li><a href="lessons/{out_name}">{html.escape(title)}</a></li>')

index = f"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ilmu Tauhid</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<header><strong>Ilmu Tauhid</strong></header>
{THEME_BAR}
<main>
<h1>Ilmu Tauhid</h1>
<p>Kumpulan materi kajian tauhid online.</p>
<ol class="toc">
{chr(10).join(items)}
</ol>
<h2>Download PDF</h2>
<ul>
{chr(10).join(f'<li><a href="assets/{new}">{html.escape(old)}</a></li>' for new, old in sorted(pdf_assets.items()))}
</ul>
</main>
</body>
</html>
"""
(docs / "index.html").write_text(index, encoding="utf-8")

CSS = """/* E-ink / book-paper reading theme */
:root{--paper:#f5f1e8;--ink:#1c1b19;--muted:#6b665c;--accent:#4a3b2a;--rule:#d9d2c3}
html{background:var(--paper)}
body{margin:0;background:var(--paper);color:var(--ink);font-family:Georgia,"Iowan Old Style","Palatino Linotype",Palatino,serif;font-size:19px;line-height:1.75;-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
header{padding:.9rem 1.25rem;border-bottom:1px solid var(--rule);background:var(--paper);font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;font-size:.9rem;letter-spacing:.02em}
header a,header strong{color:var(--accent);text-decoration:none}
main{max-width:38rem;margin:0 auto;padding:2.25rem 1.5rem 4rem}
h1,h2,h3{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;font-weight:600;color:var(--ink);line-height:1.3}
h1{font-size:1.9rem;margin-top:0}
h2{font-size:1.35rem;margin-top:2.2rem;padding-bottom:.3rem;border-bottom:1px solid var(--rule)}
p{margin:0 0 1.1rem;text-align:left;hyphens:auto}
.themes{display:flex;gap:.4rem;justify-content:flex-end;margin:0 0 1.5rem;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.themes button{padding:.3rem .8rem;border:1px solid var(--rule);border-radius:999px;background:transparent;color:var(--ink);cursor:pointer;font:inherit;font-size:.85rem}
.themes button:focus-visible{outline:2px solid var(--accent)}
.toc{padding-left:1.5rem;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.toc li{margin:.6rem 0}
a{color:var(--accent);text-decoration:underline;text-underline-offset:3px;text-decoration-thickness:1px}
img{max-width:100%;height:auto;border-radius:2px;filter:grayscale(.15) contrast(1.02)}
figure{margin:2rem 0;text-align:center}
figcaption{color:var(--muted);font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;font-size:.85rem;margin-top:.5rem}
blockquote{margin:1.5rem 0;padding:.1rem 1.1rem;border-left:3px solid var(--rule);color:var(--muted);font-style:italic}
hr{border:0;text-align:center;margin:2.5rem 0}
hr::after{content:"\\2042";color:var(--muted);font-size:1.2rem}
body.sepia{--paper:#f4ecd8;--ink:#3b2f1e;--muted:#7a6a50;--accent:#6b4a1f;--rule:#dccfae}
body.night{--paper:#1e1e1c;--ink:#d8d4c8;--muted:#9a9686;--accent:#c9b58a;--rule:#3a3934}
@media (max-width:480px){body{font-size:17px}main{padding:1.5rem 1.1rem 3rem}}
"""

(docs / "style.css").write_text(CSS, encoding="utf-8")

print(f"Built {len(pages)} lesson pages and index into {docs}")
