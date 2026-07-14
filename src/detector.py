"""
detector.py
───────────
Responsible for detecting PII in content blocks using:
  • Regex  → EMAIL, PHONE, SSN, CREDIT_CARD, DOB, IP_ADDRESS, COMPANY
  • spaCy  → PERSON only (carefully filtered)
  • Rule-based → ORG (role labels), ADDRESS (heading parser)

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
    CREDIT_CARD_PATTERN,
    DOB_PATTERN,
    EMAIL_PATTERN,
    IP_ADDRESS_PATTERN,
    ORG_MIN_TOKEN_LEN,
    PHONE_PATTERN,
    SAME_LINE_Y_TOL,
    SPACY_MODEL,
    SSN_PATTERN,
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
_EMAIL_RE       = re.compile(EMAIL_PATTERN)
_PHONE_RE       = re.compile(PHONE_PATTERN)
_SSN_RE         = re.compile(SSN_PATTERN)
_CREDIT_CARD_RE = re.compile(CREDIT_CARD_PATTERN)
_DOB_RE         = re.compile(DOB_PATTERN)
_IP_RE          = re.compile(IP_ADDRESS_PATTERN)

# Company name regex: Title-Case words followed by a legal suffix
COMPANY_SUFFIXES = (
    "Limited", "Ltd", "Ltd.",
    "Private Limited", "Private Ltd",
    "Pvt Ltd", "Pvt. Ltd.",
    "LLP", "Inc", "Inc.",
    "Corporation", "Corp.", "PLC",
)

COMPANY_REGEX = re.compile(
    r"""
    (?:
        [A-Z][A-Za-z0-9&'().,\-/]*      # First word
        (?:\s+[A-Z][A-Za-z0-9&'().,\-/]*)*
    )
    \s+
    (?:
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

# ORG names that are too generic to keep
_ORG_BLOCKLIST = {
    "board", "offer", "company", "section", "risk", "capital",
    "general", "information", "equity", "shares", "promoter",
    "director", "management", "table",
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

_ADDR_BLOCK_RE = re.compile(
    r"""^(?P<heading>
        Registered\s+Office|
        Corporate\s+Office|
        Communication\s+Address|
        Correspondence\s+Address
    )\s*$""",
    re.VERBOSE | re.IGNORECASE | re.MULTILINE,
)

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

        # 1. Regex: emails and phones
        for e in self._detect_emails(page_num, flat_text, char_to_box):
            add(e)
        for e in self._detect_phones(page_num, flat_text, char_to_box):
            add(e)

        # 2. Regex: SSN, credit card, DOB, IP
        for e in self._detect_ssns(page_num, flat_text, char_to_box):
            add(e)
        for e in self._detect_credit_cards(page_num, flat_text, char_to_box):
            add(e)
        for e in self._detect_dobs(page_num, flat_text, char_to_box):
            add(e)
        for e in self._detect_ips(page_num, flat_text, char_to_box):
            add(e)

        # 3. Regex: company names with legal suffixes
        for e in self._detect_company_suffixes(page_num, flat_text, char_to_box):
            add(e)

        # 4. Rule-based: ORG names after role labels
        for e in self._detect_orgs(page_num, flat_text, char_to_box):
            add(e)

        # 5. spaCy NER — PERSON only
        doc = self.nlp(flat_text)
        for e in self._detect_persons(page_num, doc, char_to_box):
            add(e)

        # 6. Rule-based: address heading parser
        for e in self._detect_addresses(page_num, flat_text, char_to_box):
            add(e)

        return entities

    # ─── Simple regex helper ─────────────────────────────────────────────────

    def _regex_detect(
        self,
        regex: re.Pattern,
        pii_type: str,
        page_num: int,
        text: str,
        char_to_box: list[BoundingBox | None],
    ) -> List[PIIEntity]:
        """Generic helper: run *regex* on *text* and yield PIIEntity per match."""
        results = []
        for m in regex.finditer(text):
            rects = collect_char_rects(char_to_box, m.start(), m.end())
            if rects:
                results.append(PIIEntity(
                    text=m.group(),
                    pii_type=pii_type,
                    page=page_num + 1,
                    char_start=m.start(),
                    char_end=m.end(),
                    rects=rects,
                ))
        return results

    # ─── Regex detectors ─────────────────────────────────────────────────────

    def _detect_emails(self, page_num, text, char_to_box) -> List[PIIEntity]:
        return self._regex_detect(_EMAIL_RE, PIIType.EMAIL, page_num, text, char_to_box)

    def _detect_phones(self, page_num, text, char_to_box) -> List[PIIEntity]:
        return self._regex_detect(_PHONE_RE, PIIType.PHONE, page_num, text, char_to_box)

    def _detect_ssns(self, page_num, text, char_to_box) -> List[PIIEntity]:
        return self._regex_detect(_SSN_RE, PIIType.SSN, page_num, text, char_to_box)

    def _detect_credit_cards(self, page_num, text, char_to_box) -> List[PIIEntity]:
        return self._regex_detect(_CREDIT_CARD_RE, PIIType.CREDIT_CARD, page_num, text, char_to_box)

    def _detect_dobs(self, page_num, text, char_to_box) -> List[PIIEntity]:
        return self._regex_detect(_DOB_RE, PIIType.DOB, page_num, text, char_to_box)

    def _detect_ips(self, page_num, text, char_to_box) -> List[PIIEntity]:
        return self._regex_detect(_IP_RE, PIIType.IP_ADDRESS, page_num, text, char_to_box)

    # ─── Regex company suffix detector ──────────────────────────────────────

    def _detect_company_suffixes(
        self,
        page_num: int,
        text: str,
        char_to_box: list[BoundingBox | None],
    ) -> List[PIIEntity]:
        """
        Regex-based ORG detector: matches any Title-Case phrase ending with a
        recognised legal suffix (Limited, Pvt. Ltd., LLP, etc.).
        """
        results = []
        for m in COMPANY_REGEX.finditer(text):
            company = m.group().strip()
            rects = collect_char_rects(char_to_box, m.start(), m.end())
            if not rects:
                continue
            results.append(PIIEntity(
                text=company,
                pii_type=PIIType.ORG,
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

    def _detect_orgs(
        self,
        page_num: int,
        text: str,
        char_to_box: list[BoundingBox | None],
    ) -> List[PIIEntity]:
        """
        Rule-based ORG detection: finds company names that appear immediately
        after known role labels (Book Running Lead Manager, Registrar, etc.).
        """
        results = []
        for m in _ORG_ROLE_LABEL_RE.finditer(text):
            company = m.group(1).strip().rstrip(",;.")
            if not company or len(company) < ORG_MIN_TOKEN_LEN:
                continue
            first = company.split()[0].lower()
            if first in _ORG_BLOCKLIST:
                continue
            start = m.start(1)
            end   = m.end(1)
            rects = collect_char_rects(char_to_box, start, end)
            if rects:
                results.append(PIIEntity(
                    text=company,
                    pii_type=PIIType.ORG,
                    page=page_num + 1,
                    char_start=start,
                    char_end=end,
                    rects=rects,
                ))
        return results

    # ─── Rule-based address parser ─────────────────────────────────────────────

    def _detect_addresses(
        self,
        page_num: int,
        text: str,
        char_to_box: list[BoundingBox | None],
    ) -> List[PIIEntity]:
        """
        Rule-based address parser for Red Herring Prospectuses.
        """
        results = []
        seen_ranges: set[tuple[int, int]] = set()

        def _emit(addr_text: str, start: int, end: int) -> None:
            key = (start, end)
            if key in seen_ranges:
                return
            seen_ranges.add(key)
            addr_text = addr_text.strip().rstrip(";")
            if len(addr_text) < 8:
                return
            rects = collect_char_rects(char_to_box, start, end)
            if rects:
                results.append(PIIEntity(
                    text=addr_text,
                    pii_type=PIIType.ADDRESS,
                    page=page_num + 1,
                    char_start=start,
                    char_end=end,
                    rects=rects,
                ))

        # ── Pattern A: inline colon style ───────────────────────────────────
        for m in _ADDR_INLINE_RE.finditer(text):
            _emit(m.group("addr"), m.start("addr"), m.end("addr"))

        # ── Pattern B: block / multi-line style ────────────────────────────
        lines = text.splitlines(keepends=True)

        line_starts: list[int] = []
        offset = 0
        for line in lines:
            line_starts.append(offset)
            offset += len(line)

        for m in _ADDR_BLOCK_RE.finditer(text):
            heading_end = m.end()
            heading_line_idx = next(
                (i for i, s in enumerate(line_starts) if s >= heading_end),
                len(lines) - 1
            )

            addr_lines: list[tuple[int, int, str]] = []
            for li in range(heading_line_idx, min(heading_line_idx + 12, len(lines))):
                raw_line = lines[li].rstrip("\n\r")
                stripped  = raw_line.strip()

                if not stripped:
                    if addr_lines:
                        break
                    continue

                if _ADDR_STOP_LINE_RE.match(stripped):
                    break

                start = line_starts[li]
                end   = start + len(raw_line)
                addr_lines.append((start, end, stripped))

            if len(addr_lines) >= 2:
                block_start = addr_lines[0][0]
                block_end   = addr_lines[-1][1]
                block_text  = " ".join(t for _, _, t in addr_lines)
                _emit(block_text, block_start, block_end)

        return results
