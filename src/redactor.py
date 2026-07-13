"""
redactor.py
───────────
Responsible for two distinct operations on a fitz.Document:

  highlight(entities)  – adds color-coded highlight annotations per PII type.
  redact(entities)     – permanently fills each entity's bounding box with a
                          solid black rectangle and removes the underlying text.

Both methods operate on PIIEntity objects whose .rects are already resolved,
so no search_for() is needed here.
"""
from __future__ import annotations

from typing import List

import fitz

from src.constants import HIGHLIGHT_COLORS, REDACTION_COLOR
from src.models import PIIEntity
from src.utils import group_boxes_into_lines, merge_boxes


class Redactor:
    """
    Applies highlight or redaction annotations to a fitz.Document.

    The underlying document is mutated in place; call pdf_processor.save()
    afterwards to persist the result.
    """

    def __init__(self, doc: fitz.Document) -> None:
        self.doc = doc

    # ─── Highlight ────────────────────────────────────────────────────────────

    def highlight(self, entities: List[PIIEntity]) -> int:
        """
        Add color-coded highlight annotations for all entities.

        Boxes belonging to the same entity and on the same visual line are
        merged into a single highlight rect to avoid fragmented annotations.

        Returns the total number of highlight annotations added.
        """
        total = 0
        by_page = self._group_by_page(entities)

        for page_num, page_entities in by_page.items():
            page  = self.doc.load_page(page_num - 1)
            color = None

            for entity in page_entities:
                color = HIGHLIGHT_COLORS.get(entity.pii_type, (0.5, 0.5, 0.5))
                line_groups = group_boxes_into_lines(entity.rects)

                for line in line_groups:
                    merged = merge_boxes(line)
                    if merged is None:
                        continue
                    rect  = merged.to_fitz_rect()
                    annot = page.add_highlight_annot(rect)
                    annot.set_colors(stroke=color)
                    annot.update()
                    total += 1

        return total

    # ─── Redact ───────────────────────────────────────────────────────────────

    def redact(self, entities: List[PIIEntity]) -> int:
        """
        Permanently redact (black fill) all entity bounding boxes.

        Uses PyMuPDF's built-in redaction mechanism:
          1. add_redact_annot()   – marks the area
          2. apply_redactions()   – removes underlying text and applies fill

        Returns the total number of redaction areas applied.
        """
        total = 0
        by_page = self._group_by_page(entities)

        for page_num, page_entities in by_page.items():
            page = self.doc.load_page(page_num - 1)

            for entity in page_entities:
                line_groups = group_boxes_into_lines(entity.rects)
                for line in line_groups:
                    merged = merge_boxes(line)
                    if merged is None:
                        continue
                    page.add_redact_annot(
                        merged.to_fitz_rect(),
                        fill=REDACTION_COLOR,
                    )
                    total += 1

            page.apply_redactions()

        return total

    # ─── Helpers ─────────────────────────────────────────────────────────────

    @staticmethod
    def _group_by_page(
        entities: List[PIIEntity],
    ) -> dict[int, List[PIIEntity]]:
        groups: dict[int, List[PIIEntity]] = {}
        for e in entities:
            groups.setdefault(e.page, []).append(e)
        return groups
