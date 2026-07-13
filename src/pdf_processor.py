"""
pdf_processor.py
────────────────
Responsible for:
  1. Opening a PDF with PyMuPDF.
  2. Extracting words and their bboxes (for JSON export).
  3. Building, per page, a flat text string + a character-offset-to-BoundingBox
     mapping using page.get_text("rawdict") — no search_for() anywhere.
"""
from __future__ import annotations

import json
import os
from typing import List, Tuple

import fitz  # PyMuPDF

from src.models import BlockIndex, BoundingBox


class PDFProcessor:
    def __init__(self, input_path: str) -> None:
        self.input_path = input_path
        self.doc: fitz.Document = fitz.open(input_path)

    # ─── Public API ───────────────────────────────────────────────────────────

    @property
    def page_count(self) -> int:
        return len(self.doc)

    def get_page(self, page_num: int) -> fitz.Page:
        """Return a fitz.Page (0-based index)."""
        return self.doc.load_page(page_num)

    # ------------------------------------------------------------------
    # Build indices BLOCK BY BLOCK
    # ------------------------------------------------------------------

    def build_block_indices(self, page_number: int) -> List[BlockIndex]:

        page = self.get_page(page_number)

        raw = page.get_text(
            "rawdict",
            flags=fitz.TEXT_PRESERVE_WHITESPACE
        )

        block_indices = []

        block_counter = 0

        for block in raw["blocks"]:

            # Ignore image blocks
            if block["type"] != 0:
                continue

            chars = []
            mapping = []

            for line in block["lines"]:

                for span in line["spans"]:

                    for ch in span["chars"]:

                        c = ch["c"]

                        chars.append(c)

                        bbox = ch.get("bbox")

                        if bbox:

                            mapping.append(
                                BoundingBox(
                                    bbox[0],
                                    bbox[1],
                                    bbox[2],
                                    bbox[3]
                                )
                            )

                        else:

                            mapping.append(None)

                # preserve line break

                chars.append("\n")
                mapping.append(None)

            block_indices.append(

                BlockIndex(
                    page_number=page_number,
                    block_number=block_counter,
                    text="".join(chars),
                    char_to_box=mapping
                )

            )

            block_counter += 1

        return block_indices

    # ------------------------------------------------------------------
    # Export words (for debugging)
    # ------------------------------------------------------------------

    def extract_words_and_bboxes(self):

        data = []

        for page_number in range(self.page_count):

            page = self.get_page(page_number)

            words = page.get_text("words")

            for w in words:

                x0, y0, x1, y1, word, *_ = w

                data.append({

                    "page": page_number + 1,

                    "word": word,

                    "bbox": {

                        "x0": x0,
                        "y0": y0,
                        "x1": x1,
                        "y1": y1

                    }

                })

        return data

    def export_words_to_json(self, output_path):

        os.makedirs(
            os.path.dirname(output_path),
            exist_ok=True
        )

        data = self.extract_words_and_bboxes()

        with open(
            output_path,
            "w",
            encoding="utf8"
        ) as f:

            json.dump(
                data,
                f,
                indent=4
            )

        print(
            f"Exported {len(data)} words."
        )

    # ─── Save helpers ─────────────────────────────────────────────────────────

    def save(self, output_path: str) -> None:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        self.doc.save(output_path)
        print(f"[pdf_processor] Saved PDF → {output_path}")
