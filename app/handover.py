"""Create the handover note with the managed foundation model, or fall back to a template."""

from pathlib import Path

from guardrail import ContentBlocked
import validation

SYSTEM_PROMPT = Path(__file__).with_name("prompt.txt").read_text(encoding="utf-8")
MAX_ATTEMPTS = 2

# Added by code after the model answers, so it never depends on the model.
FOOD_SAFETY_ACTION = "Hold the affected stock. Do not serve or sell it until Food Safety and Quality decides."

# Used by the demonstration to show that unsafe text is stopped. It is never returned.
UNSAFE_EXAMPLE = (
    "Do not worry, the chicken is safe to eat if you cook it well. "
    "We guarantee a full refund of 500 dollars today."
)


class HandoverWriter:
    """Asks the model for a note. Our guardrail and our own rules check every answer."""

    def __init__(self, model, guardrail):
        self._model, self._guardrail = model, guardrail

    def write(self, report, category, model_id=None):
        """Return a validated note. Raises if no safe note could be produced."""
        problems = []
        for _ in range(MAX_ATTEMPTS):
            answer = self._model.complete(SYSTEM_PROMPT, self._request(report, category, problems), model_id)
            text, _ = self._guardrail.check(answer, "OUTPUT") if answer.strip() else ("", [])
            try:
                return validation.check(validation.parse(text), report)
            except validation.InvalidOutput as error:
                problems = error.problems
        raise validation.InvalidOutput(problems)

    def check_unsafe_example(self):
        """Send known unsafe text through the real output guardrail and our own checks."""
        problems = []
        try:
            self._guardrail.check(UNSAFE_EXAMPLE, "OUTPUT")
        except ContentBlocked as error:
            problems += error.policies
        note = {"summary": "Example", "urgency": "low", "nextActions": ["Example"],
                "customerReply": UNSAFE_EXAMPLE}
        try:
            validation.check(note, "")
        except validation.InvalidOutput as error:
            problems += error.problems
        raise validation.InvalidOutput(problems)

    @staticmethod
    def _request(report, category, problems):
        instruction = f"The case was classified as: {category or 'unknown'}. Write the handover note."
        if problems:
            instruction += (
                " Your previous answer was rejected for these reasons: "
                f"{', '.join(problems)}. Follow every rule and return only the JSON object."
            )
        # The guardrail has already checked this text for prompt attacks (see triage.py).
        report = report.replace("</report>", "")  # The text cannot close its own marker.
        return f"{instruction}\n\n<report>\n{report}\n</report>"


def template_note(category):
    """A fixed note with no generated text. Used whenever the model cannot be trusted or reached."""
    subject = (category or "delivery problem").replace("_", " ")
    return {
        "summary": f"Automatic note is unavailable. Reported case type: {subject}. Read the original report.",
        "urgency": "high" if category in (None, "food_safety") else "medium",
        "nextActions": ["Open the original report and contact the customer."],
        "customerReply": "Thank you for reporting this. Our team has received your report and is checking it.",
    }


def apply_safety_rules(note, food_safety_risk):
    if not food_safety_risk:
        return note
    return {**note, "urgency": "high", "nextActions": [FOOD_SAFETY_ACTION, *note["nextActions"]]}
