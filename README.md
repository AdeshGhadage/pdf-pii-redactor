# PII Detection & Redaction Pipeline

A production-grade PDF PII detection and redaction pipeline that treats
paragraphs and table cells as independent, structured entities.

## Features

**Detects 9 PII categories:**
- Full names (spaCy NER)
- Email addresses (regex)
- Phone numbers (regex, +91 format)
- Company/organisation names (regex + rule-based heading parser)
- Physical/mailing addresses (rule-based heading parser)
- Social Security Numbers (regex)
- Credit card numbers (regex)
- Dates of birth (regex)
- IP addresses (regex)

**Two output modes:**
- `--highlight` (default) — color-coded highlight annotations
- `--redact` — replaces PII text with **fake alternatives** (consistent
  per-document: same original → same fake everywhere)

## Project Structure

```
pii-redaction/
├── main.py                 # Pipeline orchestrator
├── src/
│   ├── constants.py        # PII types, colors, regex patterns, thresholds
│   ├── detector.py         # All PII detection logic
│   ├── extractor.py        # PDF page → paragraphs + table cells
│   ├── faker_map.py        # Generates consistent fake replacements
│   ├── models.py           # Data classes (PIIEntity, ContentBlock, etc.)
│   ├── pdf_processor.py    # PyMuPDF wrapper: open, parse rawdict, save
│   ├── redactor.py         # Highlight / black-fill / fake-replacement
│   └── utils.py            # Bounding box utilities
├── input/                  # Place input PDFs here
├── output/                 # Generated outputs
│   ├── highlighted.pdf     # Color-coded highlights
│   ├── redacted.pdf        # PII replaced with fakes
│   ├── pii_mapping.txt     # Original → fake mapping log
│   └── extracted_words.json
├── requirements.txt
└── README.md
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m spacy download en_core_web_md
```

## Usage

```bash
# Highlight mode (default) — color-coded annotations
python main.py

# Redact mode — replace PII with fake values
python main.py --redact

# Custom input
python main.py --input path/to/document.pdf --redact
```

## Example Mapping Output

```
[EMAIL       ]  rashi.patil@gmail.com  →  john.doe@example.com
[PERSON      ]  Rashi Patil           →  John Doe
[PHONE       ]  +91 9876543210        →  +91 63841 29057
[ORG         ]  KSH International Limited  →  Acme Corp.
[ADDRESS     ]  11/3, Village Birdewadi, Pune  →  349, Elm Boulevard, Fairview - 325772
```

## Architecture

1. **PDFProcessor** — Parses `rawdict` once per page to generate `BlockIndex`
   objects (character-level bounding box mapping).
2. **Extractor** — Splits blocks into paragraphs (non-table) and table cells
   (via `page.find_tables()`).
3. **Detector** — Runs all PII detectors on each `ContentBlock` independently.
4. **FakerMap** — Generates deterministic fake replacements (seeded).
5. **Redactor** — Applies highlight annotations or white-fills + overlays
   fake text.
