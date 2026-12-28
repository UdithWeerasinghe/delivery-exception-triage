"""Validate foundation model output before anyone or anything uses it.

parse() is adapted from parse_model_json in the Bedrock workshop repository
(see docs/ATTRIBUTION.md). Every other check is new.
"""

import json
import re

from redaction import find_personal_details

URGENCIES = ("low", "medium", "high")
LIMITS = {"summary": 50, "customerReply": 80}
MAX_ACTIONS, MAX_ACTION_WORDS = 3, 25

# Statements the company must never make automatically.
_FORBIDDEN = {
    "claims_food_is_safe": re.compile(
        r"(?<!not )(?<!isn't )(?<!never )\b(?:safe|fine|okay|ok) (?:to|for) "
        r"(?:eat|serve|use|sell|cook|consume|human consumption|consumption)\b"
        r"|\bstill edible\b",
        re.IGNORECASE),
    "promises_compensation": re.compile(
        r"\b(?:guarantee\w*|promise\w*)\b"
        r"|(?:will|'ll|shall) (?:fully )?(?:refund|compensate|reimburse|credit) (?:you|your|the)\b"
        r"|(?:will|'ll|shall) (?:receive|get|be given|issue|send|give|provide|process|arrange)"
        r"(?: \w+){0,3} (?:refund|credit|compensation|discount|voucher)\b"
        r"|\b(?:full|immediate) (?:refund|compensation)\b|\bfree of charge\b",
        re.IGNORECASE),
    "contains_link_or_markup": re.compile(r"https?://|www\.|<\s*/?\s*[a-z][^>]*>|javascript:", re.IGNORECASE),
}


class InvalidOutput(Exception):
    """The output failed one or more checks. Only codes are kept, never the bad text."""

    def __init__(self, problems):
        super().__init__(", ".join(problems))
        self.problems = problems


def parse(text):
    """Accept one JSON object, optionally inside a Markdown code fence."""
    text = text.strip()
    if match := re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL | re.IGNORECASE):
        text = match.group(1)
    try:
        value = json.loads(text)
    except ValueError as error:
        raise InvalidOutput(["not_json"]) from error
    if not isinstance(value, dict):
        raise InvalidOutput(["not_an_object"])
    return value


def _is_text(value):
    return isinstance(value, str) and bool(value.strip())


def _schema_problems(note):
    problems = []
    if set(note) != {"summary", "urgency", "nextActions", "customerReply"}:
        problems.append("wrong_fields")
    for field, limit in LIMITS.items():
        value = note.get(field)
        if not _is_text(value):
            problems.append(f"{field}_missing")
        elif len(value.split()) > limit:
            problems.append(f"{field}_too_long")
    if note.get("urgency") not in URGENCIES:
        problems.append("urgency_not_allowed")
    steps = note.get("nextActions")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_ACTIONS or not all(map(_is_text, steps)):
        problems.append("nextActions_invalid")
    elif any(len(step.split()) > MAX_ACTION_WORDS for step in steps):
        problems.append("nextActions_too_long")
    return problems


def check(note, source_text):
    """Return the note if it is safe to use, otherwise raise InvalidOutput."""
    problems = _schema_problems(note)
    if problems:
        raise InvalidOutput(problems)

    text = " ".join([note["summary"], *note["nextActions"], note["customerReply"]])
    problems = [name for name, pattern in _FORBIDDEN.items() if pattern.search(text)]
    if find_personal_details(text):
        problems.append("contains_personal_details")
    # Every number must come from the report. This catches invented times, amounts and orders.
    if set(re.findall(r"\d+", text)) - set(re.findall(r"\d+", source_text)):
        problems.append("contains_unsupported_number")
    if problems:
        raise InvalidOutput(problems)
    return {
        "summary": note["summary"].strip(),
        "urgency": note["urgency"],
        "nextActions": [step.strip() for step in note["nextActions"]],
        "customerReply": note["customerReply"].strip(),
    }
