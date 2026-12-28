import pytest

from redaction import find_personal_details, redact


@pytest.mark.parametrize("text, kind", [
    ("Email nimali.perera@example.com today", "EMAIL"),
    ("Call 077 123 4567 now", "PHONE"),
    ("Call +94 77 123 4567 now", "PHONE"),
    ("Call 0112345678 now", "PHONE"),
    ("Call (011) 234-5678 now", "PHONE"),
    ("My NIC is 199012345678", "NATIONAL_ID"),
    ("My NIC is 901234567V", "NATIONAL_ID"),
    ("Card 4111 1111 1111 1111 was used", "CARD"),
    ("Refund to account number 1234567", "ACCOUNT"),
])
def test_masks_personal_details(text, kind):
    clean, found = redact(text)
    assert found == [kind]
    assert f"[{kind}]" in clean
    assert find_personal_details(clean) == []


@pytest.mark.parametrize("text", [
    "Order DO-48213 arrived at 14 degrees",
    "We received 12 of 20 cases at 7:30 am",
    "The account still shows the charge for DO-10001",
    "Barcode 5901234123450 is unreadable",
])
def test_keeps_business_details(text):
    assert redact(text) == (text, [])
