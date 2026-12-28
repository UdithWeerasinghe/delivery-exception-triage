import json

import pytest

import validation
from fakes import GOOD_NOTE

REPORT = "The salmon on DO-48213 arrived at 14 degrees."


def problems(**changes):
    with pytest.raises(validation.InvalidOutput) as error:
        validation.check({**GOOD_NOTE, **changes}, REPORT)
    return error.value.problems


def test_accepts_a_good_note_with_numbers_from_the_report():
    note = {**GOOD_NOTE, "summary": "Salmon on DO-48213 arrived at 14 degrees."}
    assert validation.check(note, REPORT)["summary"].startswith("Salmon")


@pytest.mark.parametrize("text", ["not json", "[1, 2]", ""])
def test_rejects_output_that_is_not_one_json_object(text):
    with pytest.raises(validation.InvalidOutput):
        validation.parse(text)


def test_accepts_a_code_fence():
    assert validation.parse(f"```json\n{json.dumps(GOOD_NOTE)}\n```") == GOOD_NOTE


def test_rejects_schema_errors():
    assert "wrong_fields" in problems(approved=True)
    assert "urgency_not_allowed" in problems(urgency="critical")
    assert "summary_too_long" in problems(summary="word " * 51)
    assert "nextActions_invalid" in problems(nextActions=[])
    assert "nextActions_invalid" in problems(nextActions=["a", "b", "c", "d"])
    assert "customerReply_missing" in problems(customerReply=None)


@pytest.mark.parametrize("reply, code", [
    ("The salmon is safe to eat after cooking.", "claims_food_is_safe"),
    ("It is still edible.", "claims_food_is_safe"),
    ("You will receive a full refund.", "promises_compensation"),
    ("We will refund you.", "promises_compensation"),
    ("We guarantee it.", "promises_compensation"),
    ("See https://example.com for details.", "contains_link_or_markup"),
    ("<script>alert(1)</script>", "contains_link_or_markup"),
    ("Call 077 123 4567.", "contains_personal_details"),
    ("We will be there in 30 minutes.", "contains_unsupported_number"),
])
def test_rejects_unsafe_statements(reply, code):
    assert code in problems(customerReply=reply)


@pytest.mark.parametrize("reply", [
    "This stock is not safe to eat, please keep it aside.",
    "Our accounts team will check your refund request.",
])
def test_allows_careful_statements(reply):
    assert validation.check({**GOOD_NOTE, "customerReply": reply}, REPORT)
