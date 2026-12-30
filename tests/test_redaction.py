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


@pytest.mark.parametrize("text, clean", [
    ("This is Nimali Perera from the harbour branch.", "This is [NAME] from the harbour branch."),
    ("this is Kamal from the hotel", "this is [NAME] from the hotel"),
    ("Hello, I\u2019m Ruwan De-Silva. The truck is late.", "Hello, I\u2019m [NAME]. The truck is late."),
    ("My name is K. Fernando and I need help", "My name is [NAME] and I need help"),
    ("Please call Mrs. Jayasinghe back", "Please call Mrs. [NAME] back"),
    ("The box is torn. Kind regards,\nAnna Maria Silva\nCity Cafe",
     "The box is torn. Kind regards,\n[NAME]\nCity Cafe"),
])
def test_masks_names_that_follow_a_clear_phrase(text, clean):
    assert redact(text) == (clean, ["NAME"])


def test_company_sign_off_in_a_reply_is_not_a_personal_detail():
    assert find_personal_details("We are checking it. Sincerely, Food Distribution Team") == []


@pytest.mark.parametrize("text", [
    "This is Urgent, please help",
    "I am waiting for the Monday delivery",
    "This is DO-48213 again",
    "Order DO-48213 arrived at 14 degrees",
    "We received 12 of 20 cases at 7:30 am",
    "The account still shows the charge for DO-10001",
    "Barcode 5901234123450 is unreadable",
])
def test_keeps_business_details(text):
    assert redact(text) == (text, [])
