"""
faker_map.py
────────────
Generates consistent fake replacements for detected PII.

Uses a simple seeded mapping so the same original text always gets the
same fake value within one pipeline run (e.g. every occurrence of
"Rashi Patil" becomes "John Doe" everywhere in the document).
"""
from __future__ import annotations

import random
import string

from src.constants import PIIType


# ─── Pre-built pools for fast, deterministic faking ──────────────────────────

_FIRST_NAMES = [
    "John", "Jane", "Peter", "Mary", "Robert", "Emily",
    "David", "Sarah", "Michael", "Laura", "James", "Anna",
    "William", "Linda", "Richard", "Susan", "Thomas", "Karen",
    "Charles", "Nancy", "Daniel", "Lisa", "Joseph", "Betty",
]

_LAST_NAMES = [
    "Doe", "Smith", "Parker", "Johnson", "Brown", "Williams",
    "Jones", "Davis", "Miller", "Wilson", "Moore", "Taylor",
    "Anderson", "Thomas", "Jackson", "White", "Harris", "Martin",
]

_ORG_PREFIXES = [
    "Acme", "Apex", "Global", "Prime", "Nova", "Stellar",
    "Zenith", "Nexus", "Pinnacle", "Atlas", "Omega", "Titan",
    "Vertex", "Summit", "Horizon", "Eclipse", "Quantum", "Shield",
]

_ORG_SUFFIXES = [
    "Corp.", "Inc.", "Ltd.", "Holdings", "Enterprises", "Group",
    "Industries", "Solutions", "Ventures", "Partners",
]

_STREET_NAMES = [
    "Oak Street", "Main Avenue", "Park Road", "Cedar Lane",
    "Elm Boulevard", "Pine Drive", "Maple Court", "Lake View Road",
]

_CITIES = [
    "Springfield", "Riverdale", "Fairview", "Greenville",
    "Madison", "Franklin", "Lakewood", "Hillcrest",
]


class FakerMap:
    """
    Keeps a consistent mapping from original PII text → fake replacement.

    Call ``get(pii_type, original_text)`` to get a fake value.
    The same (type, text) pair always returns the same fake.
    """

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)
        self._cache: dict[tuple[str, str], str] = {}
        self._name_idx = 0
        self._org_idx  = 0

    def get(self, pii_type: str, original: str) -> str:
        key = (pii_type, original)
        if key in self._cache:
            return self._cache[key]

        fake = self._generate(pii_type, original)
        self._cache[key] = fake
        return fake

    # ─── Internal generators ─────────────────────────────────────────────────

    def _generate(self, pii_type: str, original: str) -> str:
        if pii_type == PIIType.PERSON:
            return self._fake_name()
        if pii_type == PIIType.EMAIL:
            return self._fake_email(original)
        if pii_type == PIIType.PHONE:
            return self._fake_phone()
        if pii_type == PIIType.ORG:
            return self._fake_org()
        if pii_type == PIIType.ADDRESS:
            return self._fake_address()
        if pii_type == PIIType.SSN:
            return self._fake_ssn()
        if pii_type == PIIType.CREDIT_CARD:
            return self._fake_credit_card()
        if pii_type == PIIType.DOB:
            return self._fake_dob(original)
        if pii_type == PIIType.IP_ADDRESS:
            return self._fake_ip()
        return "[REDACTED]"

    def _fake_name(self) -> str:
        first = _FIRST_NAMES[self._name_idx % len(_FIRST_NAMES)]
        last  = _LAST_NAMES[self._name_idx % len(_LAST_NAMES)]
        self._name_idx += 1
        return f"{first} {last}"

    def _fake_email(self, original: str) -> str:
        # Generate an email whose local part derives from a fake name
        name = self._fake_name()
        parts = name.lower().split()
        local = ".".join(parts)
        return f"{local}@example.com"

    def _fake_phone(self) -> str:
        digits = "".join(str(self._rng.randint(0, 9)) for _ in range(10))
        return f"+91 {digits[:5]} {digits[5:]}"

    def _fake_org(self) -> str:
        prefix = _ORG_PREFIXES[self._org_idx % len(_ORG_PREFIXES)]
        suffix = _ORG_SUFFIXES[self._org_idx % len(_ORG_SUFFIXES)]
        self._org_idx += 1
        return f"{prefix} {suffix}"

    def _fake_address(self) -> str:
        num    = self._rng.randint(1, 999)
        street = self._rng.choice(_STREET_NAMES)
        city   = self._rng.choice(_CITIES)
        code   = self._rng.randint(100000, 999999)
        return f"{num}, {street}, {city} - {code}"

    def _fake_ssn(self) -> str:
        a = self._rng.randint(100, 999)
        b = self._rng.randint(10, 99)
        c = self._rng.randint(1000, 9999)
        return f"{a}-{b}-{c}"

    def _fake_credit_card(self) -> str:
        groups = [
            "".join(str(self._rng.randint(0, 9)) for _ in range(4))
            for _ in range(4)
        ]
        return " ".join(groups)

    def _fake_dob(self, original: str) -> str:
        # Preserve the original format (slashes vs dashes)
        sep = "/" if "/" in original else "-"
        m = self._rng.randint(1, 12)
        d = self._rng.randint(1, 28)
        y = self._rng.randint(1950, 2000)
        # Keep same order as original
        if original[:4].isdigit():   # YYYY-MM-DD
            return f"{y}{sep}{m:02d}{sep}{d:02d}"
        return f"{d:02d}{sep}{m:02d}{sep}{y}"

    def _fake_ip(self) -> str:
        return ".".join(str(self._rng.randint(1, 254)) for _ in range(4))
