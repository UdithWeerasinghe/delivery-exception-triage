"""Remove structured personal details inside our own code, before any other service sees them.

This is the first of two layers. Names and street addresses need language understanding,
so the Bedrock guardrail masks those in the second layer (see guardrail.py).
"""

import re


def _luhn_valid(digits):
    total = 0
    for position, character in enumerate(reversed(digits)):
        value = int(character)
        if position % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


# Order matters: the most specific patterns run first.
_PATTERNS = (
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("CARD", re.compile(r"(?<![\w-])\d(?:[ -]?\d){12,18}(?![\w-])")),
    # Sri Lankan national identity card, old and new format.
    ("NATIONAL_ID", re.compile(r"(?<![\w-])(?:\d{9}[VvXx]|(?:19|20)\d{10})(?!\w)")),
    ("PHONE", re.compile(r"(?<![\w-])(?:\+\d{1,3}[ -]?)?(?:\(\d{2,4}\)|\d{2,4})[ -]?\d{3,4}[ -]?\d{3,4}(?!\w)")),
    ("ACCOUNT", re.compile(r"(?i)\b(?:account|acc|a/c)(?:\s*(?:number|no\.?|#))?\s*[:#]?\s*(\d{6,18})\b")),
)


def _is_match(kind, value):
    digits = re.sub(r"\D", "", value)
    if kind == "CARD":
        # 13 digits can also be a product barcode, so short numbers must pass the card checksum.
        return len(digits) >= 15 or _luhn_valid(digits)
    if kind == "PHONE":
        return 9 <= len(digits) <= 15
    return True


def redact(text):
    """Return the text with placeholders and the sorted list of detail types that were masked."""
    found = set()
    for kind, pattern in _PATTERNS:
        def replace(match, kind=kind):
            if not _is_match(kind, match.group(0)):
                return match.group(0)
            found.add(kind)
            if match.groups() and match.group(1):
                return match.group(0).replace(match.group(1), f"[{kind}]")
            return f"[{kind}]"
        text = pattern.sub(replace, text)
    return text, sorted(found)


def find_personal_details(text):
    """Return the detail types still present. Used as a final check on inputs and outputs."""
    return redact(text)[1]
