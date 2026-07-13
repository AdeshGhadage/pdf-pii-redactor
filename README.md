# PII Redaction Pipeline

Detects and redacts Personally Identifiable Information (PII) from PDF documents using PyMuPDF and spaCy.

## Project Structure

```
pii-redaction/
│
├── main.py                 # Pipeline entry point
├── src/
│   ├── constants.py        # PII types, colors, regex patterns, tolerances
│   ├── models.py           # PIIEntity and BoundingBox dataclasses
│   ├── utils.py            # Pure bbox grouping / merging utilities
│   ├── detector.py         # PII detection (regex + spaCy NER + address heuristic)
│   ├── pdf_processor.py    # PDF parsing via rawdict; char-offset → bbox index
│   └── redactor.py         # Highlight and permanent redaction via PyMuPDF
├── input/                  # Drop your PDF files here
├── output/                 # Generated highlighted/redacted PDFs and JSON
├── requirements.txt
└── README.md
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

The spaCy model (`en_core_web_sm`) is downloaded automatically on first run.

## Usage

### Highlight PII (default)
```bash
python main.py
```
Produces `output/highlighted.pdf` with color-coded annotations:

| PII Type | Color  |
|----------|--------|
| Email    | 🔴 Red    |
| Phone    | 🟢 Green  |
| Person   | 🔵 Blue   |
| Org      | 🟠 Orange |
| Address  | 🟣 Purple |

### Permanently Redact PII
```bash
python main.py --redact
```
Produces `output/redacted.pdf` with solid black boxes over all detected PII.

### Custom input file
```bash
python main.py --input /path/to/document.pdf
```

## Architecture

### Key Design Decisions

| Decision | Reason |
|---|---|
| `page.get_text("rawdict")` | Gives per-character bounding boxes — no `search_for()` needed |
| Char-offset → bbox mapping | spaCy `ent.start_char` / `ent.end_char` map directly to exact rectangles |
| Regex for email & phone | Deterministic, zero false-negatives for structured patterns |
| spaCy for PERSON & ORG | NLP handles multi-token names that regex cannot |
| Line-grouping for addresses | GPE/LOC/FAC entities on consecutive lines are merged into one address block |
| `PIIEntity` dataclass | Typed, inspectable, testable — no raw dictionaries passed between modules |
| Separate `Redactor` class | Highlight and redact share the same entity list; only the annotation method differs |
