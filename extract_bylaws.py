#!/usr/bin/env python3
"""
By-law extractor using ocrmypdf + pdfplumber for improved OCR quality.
Uses the same index-first parsing approach as extract_bylaws2.py.

Usage:
    python3 extract_bylaws3.py <input.pdf> [output_dir] [--debug]
    python3 extract_bylaws3.py --from-ocr=<raw_ocr.txt> [output_dir] [--images-from=<dir>]
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image
import fitz          # pymupdf — page image rendering
import pdfplumber    # text extraction from OCR'd PDF
import pytesseract   # classification only (confidence + word count)

# ── Configuration ──────────────────────────────────────────────────────────────

DPI = 300
JPEG_QUALITY = 85
CONF_LOW    = 61   # avg confidence below this → always image
CONF_MID    = 93   # avg confidence below this, combined with few words → image
WORD_MIN    = 65   # combined with CONF_MID
WORD_STRICT = 30   # fewer than this → always image
CONF_MIX    = 90   # mixed page: moderate confidence...
WORD_MIX    = 80   # ...and low word count → include text AND image attachment
PAGE_SEP = "\x00PAGE\x00"

# ── Text normalisation (identical to extract_bylaws2.py) ───────────────────────

STRIP_PATTERNS = [
    re.compile(r"^Req:[^\n]+$", re.MULTILINE),
    re.compile(r"^© Office of the Registrar-General[^\n]*$", re.MULTILINE),
    re.compile(r"^Page \d+ of \d+\s*$", re.MULTILINE),
    re.compile(r"^[^\n]*(NSW LRS|InfoTrack|AU983900|R151187)[^\n]*$", re.MULTILINE),
    re.compile(r"^(?:/Rev:|/Prt:|/Seq:|/Doc:)[^\n]*$", re.MULTILINE),
]

_ANY_BYLAW_RE = re.compile(
    r"^[-–—•\s]*(Special\s+)?By-Law\s+(?:No\s+)?\d+",
    re.IGNORECASE | re.MULTILINE,
)

_INLINE_HEADER_RE = re.compile(
    r"^([-–—•\s]*(Special\s+)?By-Law\s+(?:No\s+)?\d+)\s*[;:\s]+([^|\n]+[a-zA-Z][^|\n]*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_CONTENT_SPLIT_RE = re.compile(
    r"\s+(By-law\s+to\b|[Aa]n? |[Tt]he |[Ii]f |[Uu]pon |PART\b|Part\b|[A-Z]{4,}\b)"
)

def _normalize(text: str) -> str:
    def _split(m: re.Match) -> str:
        header = m.group(1)
        title = m.group(3).strip().rstrip("—–-:;. \t")
        cut = _CONTENT_SPLIT_RE.search(title)
        if cut and cut.start() > 0:
            title = title[:cut.start()].strip()
        return f"{header}\n{title}" if title else m.group(0)
    return _INLINE_HEADER_RE.sub(_split, text)


def strip_cruft(text: str) -> str:
    for p in STRIP_PATTERNS:
        text = p.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ── OCR ────────────────────────────────────────────────────────────────────────

PAGE_HEADER_RE = re.compile(r"^=== PAGE (\d+) \((TEXT|IMAGE|MIXED)\).*===$")

def load_pages_from_ocr(path: str) -> list[dict]:
    """Load pages from a saved raw_ocr.txt. Classification is trusted as-is."""
    pages = []
    for block in Path(path).read_text().split("\n\n--- PAGE BREAK ---\n\n"):
        lines = block.splitlines()
        if not lines:
            continue
        m = PAGE_HEADER_RE.match(lines[0])
        if not m:
            continue
        kind = m.group(2)  # TEXT, IMAGE, or MIXED
        text = strip_cruft("\n".join(lines[1:]))
        if len(_ANY_BYLAW_RE.findall(text)) < 5:
            text = _normalize(text)
        pages.append({
            "number": int(m.group(1)),
            "text": text,
            "image_path": f"images/page-{int(m.group(1)):03d}.jpg",
            "is_image_page": kind == "IMAGE",
            "show_image": kind in ("IMAGE", "MIXED"),
        })
    print(f"Loaded {len(pages)} pages")
    return pages


def classify_page(img: Image.Image) -> tuple[bool, bool, float, int]:
    """
    Returns (is_image, is_mixed, avg_conf, word_count).
    is_image: exclude text, show image attachment only.
    is_mixed: include text AND show image attachment (drawing alongside real text).
    """
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    words  = [w for c, w in zip(data["conf"], data["text"]) if w.strip() and c > 0]
    scores = [c for c, w in zip(data["conf"], data["text"]) if w.strip() and c > 0]
    avg_conf   = sum(scores) / len(scores) if scores else 0.0
    word_count = len(words)
    is_image = (avg_conf < CONF_LOW
                or (avg_conf < CONF_MID and word_count < WORD_MIN)
                or word_count < WORD_STRICT)
    is_mixed = (not is_image
                and avg_conf < CONF_MIX
                and word_count < WORD_MIX)
    return is_image, is_mixed, avg_conf, word_count


def pil_from_fitz(pix: fitz.Pixmap) -> Image.Image:
    """Convert a fitz Pixmap to a PIL Image without touching the filesystem."""
    mode = "RGBA" if pix.alpha else "RGB"
    return Image.frombytes(mode, [pix.width, pix.height], pix.samples)


def ocr_pages(pdf_path: str, img_dir: Path, dpi: int = DPI) -> list[dict]:
    """
    Run ocrmypdf for quality OCR, classify pages via pytesseract confidence,
    extract text via pdfplumber, render page images via fitz.
    """
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        ocr_pdf = Path(tmp.name)

    print(f"Running ocrmypdf on '{pdf_path}' (this takes a few minutes) …")
    result = subprocess.run(
        ["ocrmypdf", "--force-ocr", str(pdf_path), str(ocr_pdf)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print("ocrmypdf failed:")
        print(result.stderr[-3000:] if result.stderr else "(no output)")
        ocr_pdf.unlink(missing_ok=True)
        sys.exit(1)

    doc = fitz.open(pdf_path)
    mat = fitz.Matrix(dpi / 72, dpi / 72)
    total = len(doc)

    pages = []
    with pdfplumber.open(str(ocr_pdf)) as pdf:
        for i, plumb_page in enumerate(pdf.pages, 1):
            print(f"  Page {i}/{total} …", end="\r")

            # Render page image from original PDF (for JPEG saving + classification)
            fname = f"page-{i:03d}.jpg"
            pix = doc[i - 1].get_pixmap(matrix=mat)
            img_bytes = pix.tobytes(output="jpeg", jpg_quality=JPEG_QUALITY)
            (img_dir / fname).write_bytes(img_bytes)

            # Classify using pytesseract confidence on the original page image
            pil_img = pil_from_fitz(pix)
            is_image, is_mixed, conf, words = classify_page(pil_img)

            # Extract text from ocrmypdf's higher-quality OCR layer
            if not is_image:
                raw = plumb_page.extract_text() or ""
                text = strip_cruft(raw)
                if len(_ANY_BYLAW_RE.findall(text)) < 5:
                    text = _normalize(text)
            else:
                text = ""

            pages.append({
                "number": i,
                "text": text,
                "image_path": f"images/{fname}",
                "is_image_page": is_image,
                "show_image": is_image or is_mixed,
                "confidence": round(conf, 1),
                "word_count": words,
            })

    doc.close()
    ocr_pdf.unlink(missing_ok=True)

    image_count = sum(1 for p in pages if p["is_image_page"])
    print(f"\nOCR complete. Image pages: {image_count}/{total}")
    return pages


# ── Step 1: parse the index ────────────────────────────────────────────────────

INDEX_LINE_RE = re.compile(
    r"^[-–—•|\s]*(Special\s+)?By-Law\s+(?:No\s+)?(\d{1,2})\s*[|]?\s*(.+?)\s*\d*\s*$",
    re.IGNORECASE,
)

def parse_index(pages: list[dict]) -> list[dict]:
    manifest = []
    seen = set()
    for p in pages:
        if len(_ANY_BYLAW_RE.findall(p["text"])) < 5:
            continue
        for line in p["text"].splitlines():
            m = INDEX_LINE_RE.match(line.strip())
            if not m:
                continue
            is_special = bool(m.group(1))
            number = int(m.group(2))
            title = m.group(3).strip().rstrip("0123456789 |–—-")
            title = re.sub(r"\s*\d+\s*$", "", title).strip()
            title = re.sub(r"[|_]+", "", title).strip()
            if not title:
                continue
            key = ("special" if is_special else "standard", number)
            if key in seen:
                continue
            seen.add(key)
            manifest.append({
                "type": "special" if is_special else "standard",
                "number": number,
                "title": title,
                "slug": f"special-by-law-{number}" if is_special else f"by-law-{number}",
            })
    manifest.sort(key=lambda b: (b["type"] == "special", b["number"]))
    print(f"Index parsed: {len(manifest)} by-laws expected")
    return manifest


# ── Step 2: locate each by-law in the full text ────────────────────────────────

def build_full_text(pages: list[dict]) -> tuple[str, list[int]]:
    full_text = ""
    page_starts = []
    for p in pages:
        page_starts.append(len(full_text))
        text = "" if p["is_image_page"] else p["text"]
        full_text += text + f"\n\n{PAGE_SEP}\n\n"
    return full_text, page_starts


def make_search_pattern(bylaw: dict) -> re.Pattern:
    n = bylaw["number"]
    if bylaw["type"] == "special":
        return re.compile(
            rf"^[-–—•\s]*(Special\s+By-Law\s+(?:No\s+)?{n}"
            rf"|SPECIAL\s+BY-LAW\s+NO\s+{n})\s*[|]?\s*$",
            re.IGNORECASE | re.MULTILINE,
        )
    else:
        return re.compile(
            rf"^[-–—•\s]*By-Law\s+(?:No\s+)?{n}\s*[|]?\s*$",
            re.IGNORECASE | re.MULTILINE,
        )


def find_positions(
    manifest: list[dict],
    full_text: str,
    pages: list[dict],
    page_starts: list[int],
) -> list[tuple[dict, int]]:
    positions = []
    search_from = 0
    for bylaw in manifest:
        pattern = make_search_pattern(bylaw)
        m = pattern.search(full_text, search_from)
        if not m:
            print(f"  WARNING: {bylaw['type']} by-law {bylaw['number']} not found in OCR text")
            continue
        line_start = full_text.rfind("\n", 0, m.start()) + 1
        try:
            body_start = full_text.index("\n", m.end()) + 1
        except ValueError:
            body_start = m.end()
        positions.append((bylaw, line_start, body_start))
        search_from = body_start
    return positions


# ── Step 3: extract content between positions ──────────────────────────────────

_CONTENT_LINE_RE = re.compile(
    r"^(\d+[\.\)]\s|[Aa]n? |[Tt]he |[Ii]f |[Uu]pon |[Nn]otwithstanding "
    r"|By-law\s+to\b|PART\b|Part\b|REPEALED\b|[A-Z]{4,}\b)"
)

def extract_title(text: str) -> tuple[str, str]:
    lines = text.splitlines()
    title_lines, rest_start = [], 0
    for i, line in enumerate(lines):
        s = line.strip()
        if not s:
            if title_lines:
                rest_start = i
                break
            continue
        if _CONTENT_LINE_RE.match(s) or (title_lines and len(s) > 100):
            rest_start = i
            break
        title_lines.append(s)
    title = " ".join(title_lines)
    # pdfplumber sometimes runs a section marker (PART1, PART 2) onto the same
    # line as the title — strip from that point.
    title = re.sub(r'\s+PART\s*\d.*$', '', title, flags=re.IGNORECASE).strip()
    return title, "\n".join(lines[rest_start:]).strip()


def slice_bylaws(
    positions: list[tuple[dict, int]],
    full_text: str,
    pages: list[dict],
    page_starts: list[int],
) -> list[dict]:
    bylaws = []
    for idx, (bylaw, line_start, body_start) in enumerate(positions):
        end = positions[idx + 1][1] if idx + 1 < len(positions) else len(full_text)
        body = full_text[body_start:end].replace(PAGE_SEP, "").strip()
        body = re.sub(r"\n{3,}", "\n\n", body)

        extracted_title, content = extract_title(body)
        title = extracted_title or bylaw["title"]

        attachments = [
            {"image": p["image_path"], "text": p["text"]}
            for p in pages
            if p.get("show_image", p["is_image_page"])
            and body_start <= page_starts[p["number"] - 1] < end
        ]

        bylaws.append({
            "type": bylaw["type"],
            "number": bylaw["number"],
            "title": title,
            "content": content,
            "attachments": attachments,
            "repealed": "REPEALED" in content.upper(),
            "slug": bylaw["slug"],
        })
    return bylaws


# ── Output ─────────────────────────────────────────────────────────────────────

def write_json(bylaws, path):
    path.write_text(json.dumps(bylaws, indent=2, ensure_ascii=False))
    print(f"Wrote {path}")


def write_markdown(bylaws, md_dir):
    md_dir.mkdir(parents=True, exist_ok=True)
    for b in bylaws:
        kind = "Special By-Law" if b["type"] == "special" else "By-Law"
        lines = [f"# {kind} {b['number']}: {b['title']}", ""]
        if b["repealed"]:
            lines.append("_This by-law has been repealed._")
        else:
            lines.append(b["content"])
        for att in b["attachments"]:
            lines += ["", f"![Attachment]({att['image']})"]
            if att["text"]:
                lines += ["", att["text"]]
        (md_dir / f"{b['slug']}.md").write_text("\n".join(lines) + "\n")
    print(f"Wrote {len(bylaws)} Markdown files to {md_dir}/")


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    from_ocr    = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--from-ocr=")), None)
    images_from = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--images-from=")), None)
    dpi         = int(next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--dpi=")), DPI))
    debug       = "--debug" in sys.argv

    if not args and not from_ocr:
        print(__doc__)
        sys.exit(1)

    out_dir = Path(args[0]) if from_ocr else Path(args[1]) if len(args) > 1 else Path("output3")
    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)

    if from_ocr:
        pages = load_pages_from_ocr(from_ocr)
        if images_from:
            src = Path(images_from).resolve()
            if src == img_dir.resolve():
                print(f"Images already in {img_dir}, skipping copy")
            elif src.exists():
                if img_dir.exists():
                    shutil.rmtree(img_dir)
                shutil.copytree(src, img_dir)
                print(f"Copied images from {src}")
            else:
                print(f"WARNING: --images-from path not found: {src}")
    else:
        pages = ocr_pages(args[0], img_dir, dpi=dpi)
        if debug:
            raw_path = out_dir / "raw_ocr.txt"
            def _kind(p):
                if p["is_image_page"]: return "IMAGE"
                if p.get("show_image"): return "MIXED"
                return "TEXT"
            raw_path.write_text(
                "\n\n--- PAGE BREAK ---\n\n".join(
                    f"=== PAGE {p['number']} ({_kind(p)}) conf={p.get('confidence', '?')} ===\n{p['text']}"
                    for p in pages
                )
            )
            print(f"Debug: raw OCR saved to {raw_path}")
            print("\nPage confidence scores:")
            for p in pages:
                flag = f"{_kind(p):5s}"
                print(f"  Page {p['number']:3d} [{flag}] conf={p.get('confidence', '?'):5.1f}  words={p.get('word_count', '?'):4}")

    manifest = parse_index(pages)
    full_text, page_starts = build_full_text(pages)
    positions = find_positions(manifest, full_text, pages, page_starts)
    bylaws = slice_bylaws(positions, full_text, pages, page_starts)

    print(f"Assembled {len(bylaws)} by-laws\n")
    write_json(bylaws, out_dir / "bylaws.json")
    write_markdown(bylaws, out_dir / "md")

    print("\nSummary:")
    for b in bylaws:
        kind = "Special" if b["type"] == "special" else "      "
        rep = " [REPEALED]" if b["repealed"] else ""
        att = f" ({len(b['attachments'])} image page(s))" if b["attachments"] else ""
        print(f"  {kind} By-Law {b['number']:2d}  {b['title']}{rep}{att}")


if __name__ == "__main__":
    main()
