# Strata Plan By-Laws

Static website generator for strata plan by-laws, extracted from a scanned PDF using OCR.

## Overview

The purpose is make a Strata Plan's by-laws more accessible via a static website.
In particular, we add the ability to perform text-based searches.
This can be difficult as the by-laws are often available as scanned images, not text.

## Requirements

- Python 3.10+
- [ocrmypdf](https://ocrmypdf.readthedocs.io/) (`brew install ocrmypdf`)
- Tesseract (`brew install tesseract`)
- Node.js (for `npx pagefind`)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install pytesseract pillow pdfplumber pymupdf
```

## Usage

```bash
# 1. Extract by-laws from PDF (~5 min first run)
python3 extract_bylaws.py SP-12345-By-Laws.pdf actual_output --dpi=300 --debug

# 2. Build the site
python3 build_site.py actual_output dist

# 3. Index for full-text search
npx pagefind --site dist

# 4. Preview locally
cd dist && python3 -m http.server 8080
```

After the first run, re-parsing without re-running OCR is much faster:

```bash
python3 extract_bylaws.py --from-ocr=actual_output/raw_ocr.txt actual_output
```

## Deploying

Upload the contents of `dist/` to any static web host.

## Copyright

Copyright &copy; 2026 [shawware](https://shawware.com.au "Software and services you can trust")

## License

[GPL v3](https://www.gnu.org/licenses/gpl-3.0.html)
