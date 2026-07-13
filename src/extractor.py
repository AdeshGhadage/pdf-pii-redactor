"""
extractor.py
────────────
Splits a single PDF page into two independent content streams:

  • Paragraphs  – BlockIndex objects whose bboxes do NOT overlap any table.
  • Table cells – one ContentBlock per individual cell (row × col).

Uses PDFProcessor.build_block_indices() as the single source of character-level
data, so there is exactly one rawdict parse per page.

Detection strategy:
  1. processor.build_block_indices(page_num)  → List[BlockIndex]
  2. page.find_tables()                       → locate every table bbox
  3. Each BlockIndex whose bbox overlaps a table  →  skip (table owns it)
     Each BlockIndex whose bbox is free           →  PARAGRAPH ContentBlock
  4. For TABLE_CELL: intersect all_chars (from BlockIndex list) with each
     cell bbox → build cell-specific char_to_box independently.
"""
from __future__ import annotations

from typing import List, Tuple

import fitz

from src.models import BlockIndex, BoundingBox, ContentBlock, ContentType
from src.pdf_processor import PDFProcessor


# ─── Helpers ─────────────────────────────────────────────────────────────────

def _to_fitz(bbox) -> fitz.Rect:
    return bbox if isinstance(bbox, fitz.Rect) else fitz.Rect(*bbox)


def _block_bbox(block_index: BlockIndex) -> fitz.Rect | None:
    """Derive a fitz.Rect for a BlockIndex from its non-None char boxes."""
    boxes = [b for b in block_index.char_to_box if b is not None]
    if not boxes:
        return None
    return fitz.Rect(
        min(b.x0 for b in boxes),
        min(b.y0 for b in boxes),
        max(b.x1 for b in boxes),
        max(b.y1 for b in boxes),
    )


def _overlaps(a: fitz.Rect, b: fitz.Rect, tol: float = 2.0) -> bool:
    inter = a & b
    return not inter.is_empty and (inter.width > tol or inter.height > tol)


def _char_in_cell(box: BoundingBox, cell: fitz.Rect, tol: float = 0.5) -> bool:
    return (
        box.x0 < cell.x1 - tol
        and box.x1 > cell.x0 + tol
        and box.y0 < cell.y1 - tol
        and box.y1 > cell.y0 + tol
    )


# ─── Main entry point ─────────────────────────────────────────────────────────

def extract_page_content(
    page: fitz.Page,
    page_num: int,              # 0-based
    processor: PDFProcessor,
) -> Tuple[List[ContentBlock], List[ContentBlock]]:
    """
    Extract paragraphs and table cells from *page*.

    Returns:
        (paragraphs, table_cells)
        Both are lists of ContentBlock with per-block .char_to_box mappings.
    """
    # ── 1. Build block-level indices (one rawdict parse) ──────────────────
    block_indices: List[BlockIndex] = processor.build_block_indices(page_num)

    # Flatten all chars for table-cell intersection below
    all_chars: list[tuple[str, BoundingBox]] = []
    for bi in block_indices:
        for ch, box in zip(bi.text, bi.char_to_box):
            if box is not None:
                all_chars.append((ch, box))

    # ── 2. Find tables ────────────────────────────────────────────────────
    table_rects: list[fitz.Rect]     = []
    table_cells: List[ContentBlock]  = []

    for table_idx, table in enumerate(page.find_tables()):
        t_rect = _to_fitz(table.bbox)
        table_rects.append(t_rect)

        for row_idx, row in enumerate(table.rows):
            for col_idx, cell_raw in enumerate(row.cells):
                if cell_raw is None:
                    continue

                cell_rect = _to_fitz(cell_raw)

                # Collect chars from all_chars that fall inside this cell
                cell_chars:   list[str]              = []
                cell_char_map: list[BoundingBox]     = []

                for ch, box in all_chars:
                    if _char_in_cell(box, cell_rect):
                        cell_chars.append(ch)
                        cell_char_map.append(box)

                text = "".join(cell_chars).strip()
                if not text:
                    continue

                table_cells.append(ContentBlock(
                    text         = text,
                    content_type = ContentType.TABLE_CELL,
                    page         = page_num + 1,
                    bbox         = BoundingBox(
                                       cell_rect.x0, cell_rect.y0,
                                       cell_rect.x1, cell_rect.y1,
                                   ),
                    char_to_box  = cell_char_map,
                    table_idx    = table_idx,
                    row          = row_idx,
                    col          = col_idx,
                ))

    # ── 3. Paragraphs = BlockIndex objects NOT covered by any table ───────
    paragraphs: List[ContentBlock] = []

    for bi in block_indices:
        bi_rect = _block_bbox(bi)
        if bi_rect is None:
            continue

        if any(_overlaps(bi_rect, tr) for tr in table_rects):
            continue   # this block belongs to a table

        text = bi.text.strip()
        if not text:
            continue

        paragraphs.append(ContentBlock(
            text         = text,
            content_type = ContentType.PARAGRAPH,
            page         = page_num + 1,
            bbox         = BoundingBox(
                               bi_rect.x0, bi_rect.y0,
                               bi_rect.x1, bi_rect.y1,
                           ),
            char_to_box  = bi.char_to_box,
        ))

    return paragraphs, table_cells
