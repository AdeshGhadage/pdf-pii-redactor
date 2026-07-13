"""
main.py
───────
PII Detection and Redaction Pipeline — with paragraph/table separation.

Pipeline:
  1. pdf_processor  → open PDF
  2. extractor      → per page: split into paragraphs and table cells
  3. detector       → detect_block() on each paragraph; detect_block() on
                       each table cell (rows/cols treated as independent units)
  4. redactor       → highlight (default) or permanently redact
  5. pdf_processor  → save output PDF

Run:
    python main.py [--redact] [--input <path>]

Flags:
    --redact   Permanently black-fill detected PII (irreversible).
               Default is color-coded highlights.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict
from typing import List

from src.detector import PIIDetector
from src.extractor import extract_page_content
from src.models import ContentType, PIIEntity
from src.pdf_processor import PDFProcessor
from src.redactor import Redactor

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INPUT_PDF        = os.path.join(BASE_DIR, "input", "Red Herring Prospectus.pdf")
OUTPUT_HIGHLIGHT = os.path.join(BASE_DIR, "output", "highlighted.pdf")
OUTPUT_REDACTED  = os.path.join(BASE_DIR, "output", "redacted.pdf")
OUTPUT_JSON      = os.path.join(BASE_DIR, "output", "extracted_words.json")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PII detection and redaction pipeline."
    )
    parser.add_argument("--redact", action="store_true",
                        help="Permanently redact PII (default: highlight).")
    parser.add_argument("--input", default=INPUT_PDF,
                        help="Path to the input PDF.")
    return parser.parse_args()


def _type_summary(entities: List[PIIEntity]) -> str:
    counts: dict[str, int] = defaultdict(int)
    for e in entities:
        counts[e.pii_type] += 1
    return ", ".join(f"{t}={n}" for t, n in sorted(counts.items()))


def main() -> None:
    args = parse_args()

    if not os.path.exists(args.input):
        print(f"[main] ERROR: Input PDF not found → {args.input}")
        sys.exit(1)

    output_path = OUTPUT_REDACTED if args.redact else OUTPUT_HIGHLIGHT

    # ── Step 1: Open the PDF ──────────────────────────────────────────────────
    print(f"[main] Opening PDF: {args.input}")
    processor = PDFProcessor(args.input)
    print(f"[main] Total pages: {processor.page_count}")

    # ── Step 2: Export word-level JSON (audit trail) ─────────────────────────
    print("[main] Exporting word bounding boxes → JSON …")
    processor.export_words_to_json(OUTPUT_JSON)

    # ── Step 3: Initialise detector ───────────────────────────────────────────
    print("[main] Initialising PII detector …")
    detector = PIIDetector()

    # ── Step 4: Process each page ─────────────────────────────────────────────
    all_entities:   List[PIIEntity] = []
    para_entities:  List[PIIEntity] = []
    table_entities: List[PIIEntity] = []

    total_paragraphs  = 0
    total_table_cells = 0

    print(f"\n{'─'*60}")
    print(f"{'PAGE':>5}  {'PARAS':>6}  {'CELLS':>6}  PARAGRAPH PII  |  TABLE CELL PII")
    print(f"{'─'*60}")

    for page_idx in range(processor.page_count):
        page = processor.get_page(page_idx)
        paragraphs, table_cells = extract_page_content(page, page_idx, processor)

        total_paragraphs  += len(paragraphs)
        total_table_cells += len(table_cells)

        page_para_ents:  List[PIIEntity] = []
        page_table_ents: List[PIIEntity] = []

        # ── Paragraphs ────────────────────────────────────────────────────────
        for block in paragraphs:
            found = detector.detect_block(block)
            page_para_ents.extend(found)

        # ── Table cells (each row × col is isolated) ──────────────────────────
        for cell in table_cells:
            found = detector.detect_block(cell)
            page_table_ents.extend(found)

        # Print row only if there's something to report
        if paragraphs or table_cells or page_para_ents or page_table_ents:
            para_str  = _type_summary(page_para_ents)  or "—"
            table_str = _type_summary(page_table_ents) or "—"
            print(
                f"{page_idx+1:>5}  "
                f"{len(paragraphs):>6}  "
                f"{len(table_cells):>6}  "
                f"{para_str:<20}  |  {table_str}"
            )

        para_entities.extend(page_para_ents)
        table_entities.extend(page_table_ents)
        all_entities.extend(page_para_ents)
        all_entities.extend(page_table_ents)

    print(f"{'─'*60}\n")

    # ── Step 5: Summary ───────────────────────────────────────────────────────
    print(f"[main] Content extracted:")
    print(f"         Paragraphs  : {total_paragraphs}")
    print(f"         Table cells : {total_table_cells}")
    print(f"[main] PII entities found:")
    print(f"         From paragraphs  : {len(para_entities)}  [{_type_summary(para_entities)}]")
    print(f"         From table cells : {len(table_entities)}  [{_type_summary(table_entities)}]")
    print(f"         Total            : {len(all_entities)}")

    # ── Step 6: Apply highlights or redactions ────────────────────────────────
    redactor = Redactor(processor.doc)

    if args.redact:
        print("\n[main] Applying permanent redactions …")
        count = redactor.redact(all_entities)
        print(f"[main] Redacted {count} areas.")
    else:
        print("\n[main] Applying color-coded highlights …")
        count = redactor.highlight(all_entities)
        print(f"[main] Added {count} highlight annotations.")

    # ── Step 7: Save ──────────────────────────────────────────────────────────
    processor.save(output_path)
    print("[main] Done!")


if __name__ == "__main__":
    main()
