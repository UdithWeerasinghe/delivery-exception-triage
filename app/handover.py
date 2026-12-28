"""Create the handover note with the managed foundation model, or fall back to a template."""

from pathlib import Path

from guardrail import ContentBlocked, normalise_placeholders, read_converse_trace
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
    """Calls Amazon Bedrock through the Converse API with the guardrail attached."""

    def __init__(self, client, model_id, guardrail):
        self._client, self._model_id, self._guardrail = client, model_id, guardrail

    def write(self, report, category, model_id=None):
        """Return a validated note. Raises if no safe note could be produced."""
        problems = []
        for _ in range(MAX_ATTEMPTS):
            response = self._client.converse(**self._request(report, category, problems, model_id))
            read_converse_trace(response)
            blocks = response["output"]["message"]["content"]
            text = "".join(block["text"] for block in blocks if "text" in block)
            try:
                return validation.check(validation.parse(normalise_placeholders(text)), report)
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

    def _request(self, report, category, problems, model_id):
        instruction = f"The case was classified as: {category or 'unknown'}. Write the handover note."
        if problems:
            instruction += (
                " Your previous answer was rejected for these reasons: "
                f"{', '.join(problems)}. Follow every rule and return only the JSON object."
            )
        return {
            "modelId": model_id or self._model_id,
            "system": [{"text": SYSTEM_PROMPT}],
            "messages": [{"role": "user", "content": [
                {"text": instruction},
                # Marks the untrusted part, so the prompt attack filter checks exactly this text.
                {"guardContent": {"text": {"text": report}}},
            ]}],
            "inferenceConfig": {"maxTokens": 500, "temperature": 0.0},
            "guardrailConfig": self._guardrail.converse_config,
        }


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
