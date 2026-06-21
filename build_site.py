#!/usr/bin/env python3
"""
Build a static website from bylaws.json.

Usage:
    python3 build_site.py <input_dir> <output_dir>

    input_dir  — directory containing bylaws.json and images/
    output_dir — where to write the site (created if needed)

After running, index the site for search:
    npx pagefind --site <output_dir>
"""

import json
import re
import shutil
import sys
from pathlib import Path
from html import escape

SITE_TITLE = "City Mews By-Laws"
SITE_SUBTITLE = "57–75 Buckland Street, Chippendale NSW 2008 · Strata Plan SP16884"


# ── HTML helpers ───────────────────────────────────────────────────────────────

def page(title: str, body: str, *, breadcrumb: str = "") -> str:
    crumb = f'<nav aria-label="breadcrumb"><a href="index.html">Home</a> › {escape(breadcrumb)}</nav>' if breadcrumb else ""
    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(title)} — {escape(SITE_TITLE)}</title>
  <link rel="stylesheet" href="pico.min.css">
  <style>
    :root {{ --pico-font-size: 16px; }}
    body > header {{ background: var(--pico-primary-background); padding: 1.5rem 0; margin-bottom: 0; }}
    body > header h1 {{ color: var(--pico-primary-inverse); margin: 0; font-size: 1.5rem; }}
    body > header p  {{ color: var(--pico-primary-inverse); opacity: .8; margin: .25rem 0 0; font-size: .9rem; }}
    body > header a  {{ color: var(--pico-primary-inverse); text-decoration: none; }}
    body > header > main {{ padding: 0 2.5rem; max-width: 860px; }}
    body > main {{ padding: 2rem 2.5rem; max-width: 860px; }}
    nav[aria-label="breadcrumb"] {{ margin-bottom: 1.5rem; font-size: .9rem; color: var(--pico-muted-color); }}
    .bylaw-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 1rem; }}
    .bylaw-card {{ border: 1px solid var(--pico-muted-border-color); border-radius: var(--pico-border-radius); padding: 1rem 1.25rem; text-decoration: none; color: inherit; display: block; transition: box-shadow .15s; }}
    .bylaw-card:hover {{ box-shadow: 0 2px 8px rgba(0,0,0,.1); text-decoration: none; }}
    .bylaw-card .number {{ font-size: .8rem; color: var(--pico-muted-color); margin-bottom: .25rem; }}
    .bylaw-card h3 {{ margin: 0; font-size: 1rem; }}
    .bylaw-card.repealed {{ opacity: .6; }}
    .bylaw-card.repealed h3::after {{ content: " — Repealed"; font-weight: normal; font-style: italic; }}
    .repealed-notice {{ background: var(--pico-del-color); color: #fff; padding: .5rem 1rem; border-radius: var(--pico-border-radius); margin-bottom: 1.5rem; }}
    .bylaw-content {{ line-height: 1.7; }}
    .bylaw-content p {{ margin-bottom: 0.75rem; }}
    .attachment {{ margin-top: 2rem; }}
    .attachment img {{ max-width: 100%; border: 1px solid var(--pico-muted-border-color); border-radius: var(--pico-border-radius); }}
    .attachment .ocr-text {{ font-size: .85rem; color: var(--pico-muted-color); margin-top: .5rem; white-space: pre-wrap; }}
    #search-container {{ margin-bottom: 2rem; }}
    footer {{ margin-top: 3rem; padding: 1.5rem 0; border-top: 1px solid var(--pico-muted-border-color); font-size: .85rem; color: var(--pico-muted-color); text-align: center; }}
  </style>
</head>
<body>
  <header>
    <main>
      <a href="index.html"><h1>{escape(SITE_TITLE)}</h1></a>
      <p>{escape(SITE_SUBTITLE)}</p>
    </main>
  </header>
  <main>
    {crumb}
    {body}
  </main>
  <footer>
    <p>{escape(SITE_TITLE)} · Generated from official NSW Land Registry documents</p>
  </footer>
</body>
</html>"""


def bylaw_label(b: dict) -> str:
    kind = "Special By-Law" if b["type"] == "special" else "By-Law"
    return f"{kind} {b['number']}"


# ── Index page ─────────────────────────────────────────────────────────────────

def build_index(bylaws: list[dict]) -> str:
    standard = [b for b in bylaws if b["type"] == "standard"]
    special  = [b for b in bylaws if b["type"] == "special"]

    def cards(group):
        bits = []
        for b in group:
            cls = "bylaw-card repealed" if b["repealed"] else "bylaw-card"
            bits.append(
                f'<a href="{escape(b["slug"])}.html" class="{cls}">'
                f'<div class="number">{escape(bylaw_label(b))}</div>'
                f'<h3>{escape(b["title"])}</h3>'
                f'</a>'
            )
        return "\n".join(bits)

    body = f"""
    <div id="search-container">
      <link rel="stylesheet" href="pagefind/pagefind-ui.css">
      <div id="search"></div>
      <script src="pagefind/pagefind-ui.js"></script>
      <script>window.addEventListener("DOMContentLoaded",()=>new PagefindUI({{element:"#search",showSubResults:true}}));</script>
    </div>

    <h2>By-Laws</h2>
    <div class="bylaw-grid">{cards(standard)}</div>

    <h2 style="margin-top:2rem">Special By-Laws</h2>
    <div class="bylaw-grid">{cards(special)}</div>
    """
    return page(SITE_TITLE, body)


# ── Individual by-law page ─────────────────────────────────────────────────────

def build_bylaw_page(b: dict, bylaws: list[dict]) -> str:
    label = bylaw_label(b)
    idx = bylaws.index(b)
    prev_b = bylaws[idx - 1] if idx > 0 else None
    next_b = bylaws[idx + 1] if idx < len(bylaws) - 1 else None

    nav_bits = []
    if prev_b:
        nav_bits.append(f'<a href="{escape(prev_b["slug"])}.html">← {escape(bylaw_label(prev_b))}</a>')
    if next_b:
        nav_bits.append(f'<a href="{escape(next_b["slug"])}.html">{escape(bylaw_label(next_b))} →</a>')
    nav_html = (
        f'<nav style="display:flex;justify-content:space-between;margin:0.75rem 0 1.5rem;font-size:.9rem">'
        f'{"".join(nav_bits)}</nav>'
        if nav_bits else ""
    )

    repealed_html = (
        '<p class="repealed-notice">This by-law has been repealed.</p>'
        if b["repealed"] else ""
    )

    if b["content"] and not b["repealed"]:
        # Strip annexure template content — garbled OCR of printed forms.
        body_text = re.split(r'\n+ANNEXURE', b["content"], maxsplit=1)[0].strip()
        # Render as paragraphs: double newline → paragraph break,
        # single newline → space (collapses OCR soft-wraps).
        paras = re.split(r'\n{2,}', body_text)
        inner = "".join(
            f"<p>{escape(re.sub(chr(10), ' ', p.strip()))}</p>"
            for p in paras if p.strip()
        )
        content_html = f'<div class="bylaw-content" data-pagefind-body>{inner}</div>'
    else:
        content_html = ""

    attachments_html = ""
    for i, att in enumerate(b.get("attachments", []), 1):
        ocr = ""
        attachments_html += f"""
        <div class="attachment">
          <p><strong>Attachment {i}</strong></p>
          <img src="{escape(att["image"])}" alt="Attachment {i} for {escape(label)}" loading="lazy">
          {ocr}
        </div>"""

    body = f"""
    <h2 data-pagefind-meta="title">{escape(label)}: {escape(b["title"])}</h2>
    {nav_html}
    {repealed_html}
    {content_html}
    {attachments_html}
    """
    return page(f"{label}: {b['title']}", body, breadcrumb=f"{label}: {b['title']}")


# ── Build ──────────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)

    in_dir  = Path(sys.argv[1])
    out_dir = Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)

    bylaws = json.loads((in_dir / "bylaws.json").read_text())

    # Landing page
    (out_dir / "index.html").write_text(build_index(bylaws))
    print("Wrote index.html")

    # One page per by-law
    for b in bylaws:
        html = build_bylaw_page(b, bylaws)
        (out_dir / f"{b['slug']}.html").write_text(html)
    print(f"Wrote {len(bylaws)} by-law pages")

    # Copy images
    src_images = in_dir / "images"
    dst_images = out_dir / "images"
    if src_images.exists():
        if dst_images.exists():
            shutil.rmtree(dst_images)
        shutil.copytree(src_images, dst_images)
        print(f"Copied images/")

    # Copy Pico CSS if present alongside this script
    pico = Path(__file__).parent / "pico.min.css"
    if pico.exists():
        shutil.copy(pico, out_dir / "pico.min.css")
        print("Copied pico.min.css")
    else:
        print("WARNING: pico.min.css not found — run: curl -fsSL https://cdn.jsdelivr.net/npm/@picocss/pico@2/css/pico.min.css -o pico.min.css")

    print(f"\nSite written to {out_dir}/")
    print("Next step — index for search:")
    print(f"  npx pagefind --site {out_dir}")


if __name__ == "__main__":
    main()
