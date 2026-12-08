"""Small helpers shared by the inventory API and the spreadsheet importer."""

import re


def cas_valid(cas: str) -> bool:
    """CAS Registry Number check digit: 7732-18-5 (water) → valid."""
    m = re.fullmatch(r"(\d{2,7})-(\d{2})-(\d)", cas)
    if not m:
        return False
    digits = (m.group(1) + m.group(2))[::-1]
    return sum((i + 1) * int(d) for i, d in enumerate(digits)) % 10 == int(m.group(3))
