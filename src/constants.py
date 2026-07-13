# ─── PII Entity Types ────────────────────────────────────────────────────────
class PIIType:
    EMAIL   = "EMAIL"
    PHONE   = "PHONE"
    PERSON  = "PERSON"
    ORG     = "ORG"
    ADDRESS = "ADDRESS"


# ─── Highlight Colors (R, G, B) — values in [0, 1] ───────────────────────────
HIGHLIGHT_COLORS = {
    PIIType.EMAIL:   (0.98, 0.36, 0.36),   # Red
    PIIType.PHONE:   (0.25, 0.78, 0.52),   # Green
    PIIType.PERSON:  (0.24, 0.62, 0.96),   # Blue
    PIIType.ORG:     (1.00, 0.65, 0.00),   # Orange
    PIIType.ADDRESS: (0.80, 0.40, 0.90),   # Purple
}

# ─── Redaction fill color ─────────────────────────────────────────────────────
REDACTION_COLOR = (0.0, 0.0, 0.0)  # Black

# ─── Grouping tolerances (in PDF points) ─────────────────────────────────────
# Two rects on the same line are merged when the x-gap is ≤ this value
SAME_LINE_X_TOL = 4.0
# Two rects are on "consecutive lines" when their y-gap is ≤ this value
SAME_LINE_Y_TOL = 2.0

# Address block: consecutive-line rects to merge into one block
ADDRESS_LINE_Y_GAP = 14.0   # ~1 line height in pts

# Minimum token length to consider as a meaningful ORG
ORG_MIN_TOKEN_LEN = 3

# spaCy model name
SPACY_MODEL = "en_core_web_md"

# Regex Patterns
EMAIL_PATTERN = r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}'

# Indian phone: +91 followed by 10 digits (with optional separators)
PHONE_PATTERN = r'\+91[\d\s()-]+'
