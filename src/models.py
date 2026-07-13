from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class BoundingBox:
    """Represents a single axis-aligned bounding rectangle in PDF points."""
    x0: float
    y0: float
    x1: float
    y1: float

    def to_fitz_rect(self):
        """Convert to a fitz.Rect for PyMuPDF operations."""
        import fitz
        return fitz.Rect(self.x0, self.y0, self.x1, self.y1)

    @staticmethod
    def from_fitz_rect(rect) -> "BoundingBox":
        return BoundingBox(rect.x0, rect.y0, rect.x1, rect.y1)

    @staticmethod
    def merge(boxes: List["BoundingBox"]) -> "BoundingBox":
        """Merge a list of BoundingBoxes into one that contains them all."""
        return BoundingBox(
            x0=min(b.x0 for b in boxes),
            y0=min(b.y0 for b in boxes),
            x1=max(b.x1 for b in boxes),
            y1=max(b.y1 for b in boxes),
        )


@dataclass
class PIIEntity:
    """
    A single detected PII entity.

    Attributes:
        text        – The matched text string.
        pii_type    – One of the PIIType constants.
        page        – 1-based page number.
        char_start  – Character offset (start) in the page's flat text.
        char_end    – Character offset (end, exclusive) in the page's flat text.
        rects       – List of BoundingBoxes covering the entity on the page.
    """
    text:       str
    pii_type:   str
    page:       int
    char_start: int
    char_end:   int
    rects:      List[BoundingBox] = field(default_factory=list)

    @property
    def merged_rect(self) -> BoundingBox | None:
        """Return a single bounding box that spans all rects."""
        if not self.rects:
            return None
        return BoundingBox.merge(self.rects)


class ContentType:
    """The structural origin of a text block."""
    PARAGRAPH  = "PARAGRAPH"
    TABLE_CELL = "TABLE_CELL"


@dataclass
class ContentBlock:
    """
    A single logical unit of content extracted from a PDF page.

    Paragraphs come from freeform text blocks.
    Table cells come from page.find_tables() — each cell is its own block.

    Attributes:
        text          – Raw text of this block.
        content_type  – ContentType.PARAGRAPH or ContentType.TABLE_CELL.
        page          – 1-based page number.
        bbox          – Bounding box of the whole block / cell on the page.
        char_to_box   – Per-character BoundingBox list, indexed relative to
                        *this block's* flat text (not the whole page).
        table_idx     – Index of the parent table (TABLE_CELL only).
        row           – Row index inside the table (TABLE_CELL only).
        col           – Column index inside the table (TABLE_CELL only).
    """
    text:         str
    content_type: str
    page:         int
    bbox:         BoundingBox
    char_to_box:  List[Optional[BoundingBox]] = field(default_factory=list)
    table_idx:    Optional[int] = None
    row:          Optional[int] = None
    col:          Optional[int] = None


@dataclass
class BlockIndex:
    """
    A single text block extracted from a PDF page via rawdict.

    Produced by PDFProcessor.build_block_indices() — one instance per
    text block (fitz block type 0).  Image blocks are skipped.

    Attributes:
        page_number   – 0-based page index (matches fitz conventions).
        block_number  – Sequential counter of text blocks on this page.
        text          – Flat string of every character in the block,
                        with '\\n' inserted at each line boundary.
        char_to_box   – Per-character BoundingBox list (or None for the
                        synthetic newline characters we insert).
                        Indexed 1-to-1 with the characters in .text.
    """
    page_number:  int
    block_number: int
    text:         str
    char_to_box:  List[Optional[BoundingBox]] = field(default_factory=list)
