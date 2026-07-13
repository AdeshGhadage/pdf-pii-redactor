"""
detector.py
───────────
Responsible for detecting PII in content blocks using:
  • Regex  → EMAIL, PHONE  (structured / deterministic)
  • spaCy  → PERSON, ORG   (NLP-based; carefully filtered)
  • Line-grouping heuristic → ADDRESS

Works on ContentBlock objects produced by extractor.py (paragraphs and
table cells are processed independently). No page.search_for() is used.
"""
from __future__ import annotations

import re
import subprocess
import sys
from typing import List

import spacy
from spacy.language import Language

from src.constants import (
    ADDRESS_LINE_Y_GAP,
    EMAIL_PATTERN,
    ORG_MIN_TOKEN_LEN,
    PHONE_PATTERN,
    SAME_LINE_Y_TOL,
    SPACY_MODEL,
    PIIType,
)
from src.models import BoundingBox, ContentBlock, PIIEntity
from src.utils import (
    collect_char_rects,
    group_boxes_into_lines,
    merge_boxes,
    merge_consecutive_line_groups,
)

# Pre-compiled regexes
_EMAIL_RE = re.compile(EMAIL_PATTERN)
_PHONE_RE = re.compile(PHONE_PATTERN)

# List of company suffixes to help identify ORG entities
COMPANY_SUFFIXES = (
    "Limited",
    "Ltd",
    "Ltd.",
    "Private Limited",
    "Private Ltd",
    "Pvt Ltd",
    "Pvt. Ltd.",
    "LLP",
    "Inc",
    "Inc.",
    "Corporation",
    "Corp.",
    "PLC",
)

COMPANY_REGEX = re.compile(
    r"""
    (?:
        [A-Z][A-Za-z0-9&'().,\-/]*      # First word
        (?:\s+[A-Z][A-Za-z0-9&'().,\-/]*)*
    )
    \s+
    (
        Private\s+Limited|
        Private\s+Ltd\.?|
        Pvt\.?\s+Ltd\.?|
        Limited|
        Ltd\.?|
        LLP|
        Inc\.?|
        Corporation|
        Corp\.?|
        PLC
    )
    """,
    re.VERBOSE,
)

# spaCy labels considered as address signals
_ADDR_LABELS = {
    "address",
    "registered office",
    "corporate office",
    "office",
    "road",
    "street",
    "lane",
    "sector",
    "district",
    "taluka",
    "village",
    "building",
    "tower",
    "floor",
    "near",
    "post",
}

# ORG names that are too generic to keep
_ORG_BLOCKLIST = {

    "board",

    "offer",

    "company",

    "section",

    "risk",

    "capital",

    "general",

    "information",

    "equity",

    "shares",

    "promoter",

    "director",

    "management",

    "table"

}


# ─── Rule-based: ORG role labels ─────────────────────────────────────────────
_ORG_ROLE_LABEL_RE = re.compile(
    r"""(?:
        Book\s+Running\s+Lead\s+Managers?|
        Book\s+Running\s+Managers?|
        Lead\s+Managers?|
        Co-?Managers?|
        Registrar\s+(?:to\s+the\s+(?:Issue|Offer))?|
        Transfer\s+Agents?|
        Statutory\s+Auditors?|
        Legal\s+Advisors?|
        Bankers?\s+to\s+the\s+(?:Issue|Offer)|
        Underwriters?|
        Selling\s+Shareholders?|
        Debenture\s+Trustees?|
        Compliance\s+Officer
    )\s*:\s*
    ([A-Z][A-Za-z0-9\s&'().\-/,]*?
    (?:Limited|Ltd\.?|LLP|Pvt\.?\s*Ltd\.?|Inc\.?|PLC|Corporation|Corp\.)?)
    (?=\s*[\n;]|$)
    """,
    re.VERBOSE | re.IGNORECASE,
)

# ─── Rule-based: Address heading patterns ─────────────────────────────────────
# Pattern A — Inline: "Registered Office: <address until newline/semicolon>"
_ADDR_INLINE_RE = re.compile(
    r"""(?P<heading>
        Registered\s+Office|
        Corporate\s+Office|
        Communication\s+Address|
        Correspondence\s+Address|
        Mailing\s+Address|
        Regd\.?\s+Office
    )\s*:\s*
    (?P<addr>[^\n;]{10,})""",
    re.VERBOSE | re.IGNORECASE,
)

# Pattern B — Block: heading on its own line, address follows on subsequent lines
_ADDR_BLOCK_RE = re.compile(
    r"""^(?P<heading>
        Registered\s+Office|
        Corporate\s+Office|
        Communication\s+Address|
        Correspondence\s+Address
    )\s*$""",
    re.VERBOSE | re.IGNORECASE | re.MULTILINE,
)

# Lines that signal end of an address block
_ADDR_STOP_LINE_RE = re.compile(
    r"^(?:Tel|Telefax|Fax|Website|CIN|GSTIN|PAN|Email|E-mail|\*|\d+\.\s).*$",
    re.IGNORECASE,
)


def _load_spacy() -> Language:
    try:
        return spacy.load(SPACY_MODEL)
    except OSError:
        print(f"[detector] Downloading spaCy model '{SPACY_MODEL}'…")
        subprocess.check_call(
            [sys.executable, "-m", "spacy", "download", SPACY_MODEL]
        )
        return spacy.load(SPACY_MODEL)


class PIIDetector:
    """
    Detects PII entities on a single page.

    Usage:
        detector = PIIDetector()
        entities = detector.detect(page_num, flat_text, char_to_box)
    """

    def __init__(self) -> None:
        self.nlp: Language = _load_spacy()

    # ─── ContentBlock entry point ─────────────────────────────────────────────

    def detect_block(self, block: ContentBlock) -> List[PIIEntity]:
        """
        Detect PII in a single ContentBlock (paragraph or table cell).

        The block's .char_to_box is indexed relative to block.text,
        so char offsets in returned PIIEntity objects are also relative
        to the block's text — but .rects hold absolute page coordinates.
        """
        return self.detect(
            page_num    = block.page - 1,   # convert back to 0-based
            flat_text   = block.text,
            char_to_box = block.char_to_box,
        )

    # ─── Full-page entry point (kept for backward compat) ────────────────────

    def detect(
        self,
        page_num: int,           # 0-based
        flat_text: str,
        char_to_box: list[BoundingBox | None],
    ) -> List[PIIEntity]:
        """
        Run all detectors and return a deduplicated list of PIIEntity objects.
        """
        entities: List[PIIEntity] = []
        seen_spans: set[tuple[int, int, int, str]] = set()

        def add(entity: PIIEntity) -> None:
            key = (entity.page, entity.char_start, entity.char_end, entity.pii_type)
            if key not in seen_spans and entity.rects:
                seen_spans.add(key)
                entities.append(entity)

        # 1. Regex detectors (highest confidence)
        for e in self._detect_emails(page_num, flat_text, char_to_box):
            add(e)
        for e in self._detect_phones(page_num, flat_text, char_to_box):
            add(e)

        # 2. spaCy NER
        doc = self.nlp(flat_text)
        for e in self._detect_persons(page_num, doc, char_to_box):
            add(e)
        for e in self._detect_orgs(page_num, doc, char_to_box):
            add(e)

        # 3. Address heuristic (uses GPE/LOC/FAC + line grouping)
        for e in self._detect_addresses(page_num, doc, char_to_box):
            add(e)

        return entities

    # ─── Regex detectors ─────────────────────────────────────────────────────

    def _detect_emails(
        self,
        page_num: int,
        text: str,
        char_to_box: list[BoundingBox | None],
    ) -> List[PIIEntity]:
        results = []
        for m in _EMAIL_RE.finditer(text):
            rects = collect_char_rects(char_to_box, m.start(), m.end())
            if rects:
                results.append(PIIEntity(
                    text=m.group(),
                    pii_type=PIIType.EMAIL,
                    page=page_num + 1,
                    char_start=m.start(),
                    char_end=m.end(),
                    rects=rects,
                ))
        return results

    def _detect_phones(
        self,
        page_num: int,
        text: str,
        char_to_box: list[BoundingBox | None],
    ) -> List[PIIEntity]:
        results = []

        for m in _PHONE_RE.finditer(text):
            rects = collect_char_rects(char_to_box, m.start(), m.end())
            if rects:
                results.append(PIIEntity(
                    text=m.group(),
                    pii_type=PIIType.PHONE,
                    page=page_num + 1,
                    char_start=m.start(),
                    char_end=m.end(),
                    rects=rects,
                ))
        return results

    # ─── spaCy NER detectors ─────────────────────────────────────────────────

    def _detect_persons(self, page_num, doc, char_to_box) -> List[PIIEntity]:
        results = []
        for ent in doc.ents:
            if ent.label_ != "PERSON":
                continue

            cleaned = ent.text.strip()

            if len(cleaned) < 3 or cleaned.isdigit():
                continue

            tokens = cleaned.split()
            if len(tokens) < 2:
                continue

            rects = collect_char_rects(char_to_box, ent.start_char, ent.end_char)
            if rects:
                results.append(
                    PIIEntity(
                        text=cleaned,
                        pii_type=PIIType.PERSON,
                        page=page_num + 1,
                        char_start=ent.start_char,
                        char_end=ent.end_char,
                        rects=rects,
                    )
                )

        return results

    def _detect_orgs(self, page_num, doc, char_to_box) -> List[PIIEntity]:
        results = []
        for ent in doc.ents:
            if ent.label_ not in _ORG_LABELS:
                continue
            cleaned = ent.text.strip().replace("\n", " ")

            # Filter: too short, blocked, or all digits
            first_token = cleaned.split()[0].lower().rstrip(".,;")
            if (
                len(cleaned) < ORG_MIN_TOKEN_LEN
                or first_token in _ORG_BLOCKLIST
                or cleaned.replace(" ", "").isdigit()
            ):
                continue

            rects = collect_char_rects(char_to_box, ent.start_char, ent.end_char)
            if rects:
                results.append(PIIEntity(
                    text=cleaned,
                    pii_type=PIIType.ORG,
                    page=page_num + 1,
                    char_start=ent.start_char,
                    char_end=ent.end_char,
                    rects=rects,
                ))
        return results

    # ─── Address heuristic ───────────────────────────────────────────────────

    def _detect_addresses(self, page_num, doc, char_to_box) -> List[PIIEntity]:
        """
        Detect addresses by:
          1. Gathering all address type entities.
          2. Collecting their per-char bounding boxes.
          3. Grouping those boxes into lines.
          4. Merging consecutive lines within ADDRESS_LINE_Y_GAP into one block.

        Each merged block becomes one ADDRESS entity whose rects list holds
        a single merged BoundingBox.
        """
        all_rects: list[BoundingBox] = []
        spans: list[tuple[int, int, str]] = []   # (start, end, text)

        for ent in doc.ents:
            if ent.label_ not in _ADDR_LABELS:
                continue
            cleaned = ent.text.strip()
            if len(cleaned) < 2:
                continue
            rects = collect_char_rects(char_to_box, ent.start_char, ent.end_char)
            all_rects.extend(rects)
            spans.append((ent.start_char, ent.end_char, cleaned))

        if not all_rects:
            return []

        lines  = group_boxes_into_lines(all_rects, y_tol=SAME_LINE_Y_TOL)
        blocks = merge_consecutive_line_groups(lines, y_gap=ADDRESS_LINE_Y_GAP)

        results = []
        for block_box in blocks:
            # Reconstruct text from all spans whose rects fall inside this block
            block_texts = []
            block_rects = []
            block_start = None
            block_end   = None

            for start, end, txt in spans:
                span_rects = collect_char_rects(char_to_box, start, end)
                if not span_rects:
                    continue
                span_merged = merge_boxes(span_rects)
                # Check overlap with the block bounding box
                if (
                    span_merged is not None
                    and span_merged.x0 < block_box.x1
                    and span_merged.x1 > block_box.x0
                    and span_merged.y0 < block_box.y1
                    and span_merged.y1 > block_box.y0
                ):
                    block_texts.append(txt)
                    block_rects.extend(span_rects)
                    block_start = start if block_start is None else min(block_start, start)
                    block_end   = end   if block_end   is None else max(block_end, end)

            if block_texts and block_start is not None:
                results.append(PIIEntity(
                    text=", ".join(block_texts),
                    pii_type=PIIType.ADDRESS,
                    page=page_num + 1,
                    char_start=block_start,
                    char_end=block_end,
                    rects=block_rects,
                ))

        return results
