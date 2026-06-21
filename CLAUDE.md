# Strata Plan By-Laws — Project Notes

Static website generated from a scanned strata plan PDF.

## Pipeline

```
PDF → ocrmypdf → pdfplumber → bylaws.json → dist/ → upload to host
```

```bash
source .venv/bin/activate

# 1. Full OCR run (~5 min at 300 dpi) — saves images + raw_ocr.txt
python3 extract_bylaws.py SP-12345-By-Laws.pdf actual_output --dpi=300 --debug

# 2. Fast re-parse from saved OCR (seconds) — use after editing parser logic only
#    Note: image/text classification is stored in raw_ocr.txt; re-running OCR is
#    required if classification thresholds (CONF_LOW, CONF_MID etc.) change.
python3 extract_bylaws.py --from-ocr=actual_output/raw_ocr.txt actual_output

# 3. Build site
python3 build_site.py actual_output dist

# 4. Index for full-text search (run once after build)
npx pagefind --site dist

# 5. Serve locally — search requires HTTP, won't work on file://
cd dist && python3 -m http.server 8080
```

## Files

| File | Purpose |
|------|---------|
| `extract_bylaws.py` | Main extractor — ocrmypdf + pdfplumber + hybrid classification |
| `build_site.py` | Generates static HTML from `bylaws.json` |
| `pico.min.css` | Bundled CSS framework (Pico v2) |
| `actual_output/` | Current OCR output (300 dpi, ocrmypdf + pdfplumber) |
| `dist/` | Built site — upload this to shared hosting |

## Dependencies

```bash
# System (via Homebrew)
brew install tesseract ocrmypdf

# Python (in .venv)
pip install pytesseract pillow pdfplumber pymupdf

# Node (via npx, no install needed)
npx pagefind --site dist
```

## Architecture: extract_bylaws.py

**Hybrid OCR pipeline** — ocrmypdf for text quality, pytesseract for classification.

### OCR pipeline

1. **ocrmypdf** runs on the input PDF (`--force-ocr`), applying automatic deskewing, noise reduction, and Tesseract preprocessing. Outputs a temporary searchable PDF.

2. **pdfplumber** extracts text per page from the ocrmypdf output — significantly cleaner than raw pytesseract character recognition.

3. **fitz (pymupdf)** renders page images from the *original* PDF at 300 dpi for JPEG saving and classification input.

4. **pytesseract.image_to_data** runs on each fitz-rendered image to get per-word confidence scores for classification. Text content comes from pdfplumber, not pytesseract.

### Page classification

Each page is classified as TEXT, IMAGE, or MIXED using pytesseract confidence scores:

| Condition | Classification |
|-----------|---------------|
| `avg_conf < CONF_LOW (61)` | IMAGE — tesseract mostly failed |
| `avg_conf < CONF_MID (93)` AND `word_count < WORD_MIN (65)` | IMAGE — drawing with legible labels |
| `word_count < WORD_STRICT (30)` | IMAGE — title/form page |
| `avg_conf < CONF_MIX (90)` AND `word_count < WORD_MIX (80)` | MIXED — drawing alongside real text |
| otherwise | TEXT |

- **IMAGE**: text excluded from parsing; JPG attached to the enclosing by-law.
- **MIXED**: text included in by-law body AND JPG shown as attachment.
- **TEXT**: pdfplumber text used for parsing.

Thresholds are constants at the top of `extract_bylaws.py`. Use `--debug` to print per-page confidence and word count for diagnosis when tuning.

### Index-first parsing

1. **Parse index pages** — OCR pages 2–3 contain an authoritative list of all by-laws. Detected by having ≥ 5 by-law references per page. Produces a manifest of `{type, number, title, slug}`.

2. **Normalise inline headers** — some by-laws have number+title on one line (`Special By-law 31 Lot 20 Works`, `SPECIAL BY-LAW NO 28 : Lot 7 Works`). A pre-processing step splits these onto two lines so the header pattern can match. Only applied to non-index pages.

3. **Locate each by-law** — for each entry in the manifest, search `full_text` for its header pattern (requiring `\s*$` so index entries with trailing page numbers don't match). Search advances sequentially, preventing cross-references from matching.

4. **Slice content** — body runs from after the header line (`body_start`) to the start of the next header line (`line_start` of next). Using `line_start` not `body_start` of the next entry prevents the next header appearing at the bottom of the current by-law.

## Known OCR Formats

The PDF uses several header formats across different by-laws:

| Format | Example |
|--------|---------|
| Two-line standard | `By-Law 1\nNoise` |
| Two-line with leading dash | `- Special By-Law 8\nHours of works` |
| Inline (number + title) | `Special By-law 31 Lot 20 Works` |
| Inline with separator | `SPECIAL BY-LAW NO 28 : Lot 7 Works` |
| Inline with semicolon | `SPECIAL BY-LAW NO 29 ; Lot 37 Works` |

## OCR Quality

- **300 dpi + ocrmypdf**: current working configuration. ocrmypdf's built-in deskewing and noise removal produces noticeably cleaner text than raw pytesseract, particularly for handwritten annotations and dense legal prose.
- **Classification uses pytesseract, not pdfplumber word count**: after ocrmypdf, pdfplumber produces more words per drawing page (e.g. page 78: 276→580), making word count alone unreliable for classification. pytesseract confidence on the fitz-rendered original image is a better signal.
- **Thresholds tuned to fitz rendering**: fitz renders pages at slightly different contrast than pdf2image. Current values (CONF_LOW=61, CONF_MID=93, WORD_MIN=65) are tuned for fitz output.

The OCR text has not been manually proofread. For any by-law where precision matters, verify against the original PDF. Errors can be corrected by editing `bylaws.json` directly before running `build_site.py`.

## Site Structure

```
dist/
  index.html               # landing page — search bar + card grid of all by-laws
  by-law-1.html            # one page per by-law
  special-by-law-1.html
  ...
  images/page-NNN.jpg      # one JPG per PDF page (used for drawing attachments)
  pico.min.css             # bundled — site works without internet
  pagefind/                # generated by npx pagefind — full-text search index
```

## By-Law Counts

| Type | Count |
|------|-------|
| Standard by-laws | 17 (1–17) |
| Special by-laws | 32 (1–32, with 8 repealed) |
| **Total** | **49** |
