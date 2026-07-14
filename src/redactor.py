"""
redactor.py
───────────
Responsible for three distinct operations on a fitz.Document:

  highlight(entities)          – adds color-coded highlight annotations.
  redact(entities)             – permanently black-fills each entity's bbox
                                  and removes the underlying text.
  redact_with_fake(entities, faker_map)
                               – replaces each PII occurrence with a fake
                                  value from the FakerMap, overlaying the
                                  replacement text on the same bounding box.

All methods operate on PIIEntity objects whose .rects are already resolved.
"""
from __future__ import annotations

from typing import List

import fitz

from src.constants import HIGHLIGHT_COLORS, REDACTION_COLOR
from src.faker_map import FakerMap
from src.models import PIIEntity
from src.utils import group_boxes_into_lines, merge_boxes


class Redactor:
    """
    Applies highlight, black-fill, or fake-replacement redaction to a
    fitz.Document.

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

    # ─── Redact (black fill) ─────────────────────────────────────────────────

    def redact(self, entities: List[PIIEntity]) -> int:
        """
        Permanently redact (black fill) all entity bounding boxes.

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

    # ─── Redact with fake replacement text ───────────────────────────────────

    def redact_with_fake(
        self,
        entities: List[PIIEntity],
        faker: FakerMap,
    ) -> int:
        """
        Replace each detected PII span with a fake alternative.

        Steps per entity:
          1. White-fill the original bounding box (erases old text).
          2. Insert the fake replacement text in the same position.
          3. Fit the font size to the bounding box width.

        Returns the total number of replacements made.
        """
        total = 0
        by_page = self._group_by_page(entities)

        for page_num, page_entities in by_page.items():
            page = self.doc.load_page(page_num - 1)

            # First pass: add redaction annotations with white fill
            for entity in page_entities:
                line_groups = group_boxes_into_lines(entity.rects)
                for line in line_groups:
                    merged = merge_boxes(line)
                    if merged is None:
                        continue
                    page.add_redact_annot(
                        merged.to_fitz_rect(),
                        fill=(1, 1, 1),   # white fill to erase original
                    )

            # Apply all redactions at once (removes underlying text)
            page.apply_redactions()

            # Second pass: overlay fake text
            for entity in page_entities:
                fake_text = faker.get(entity.pii_type, entity.text)

                # Use the merged bounding box of the whole entity
                merged = merge_boxes(entity.rects)
                if merged is None:
                    continue

                rect = merged.to_fitz_rect()

                # Calculate font size to fit within the box width
                # Start with box height as font size, shrink if text is wider
                fontsize = min(rect.height * 0.85, 11)
                text_width = fitz.get_text_length(fake_text, fontname="helv", fontsize=fontsize)

                if text_width > rect.width and text_width > 0:
                    fontsize = fontsize * (rect.width / text_width) * 0.95

                fontsize = max(fontsize, 4)  # minimum readable size

                # Insert replacement text
                text_point = fitz.Point(rect.x0, rect.y1 - 1)
                page.insert_text(
                    text_point,
                    fake_text,
                    fontname="helv",
                    fontsize=fontsize,
                    color=(0, 0, 0),
                )
                total += 1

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
