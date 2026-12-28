"""Amazon Bedrock Guardrails as an independent safety service.

ApplyGuardrail checks text without calling a foundation model. We use it to mask names and
addresses and to stop prompt attacks before the report reaches the classifier or the
foundation model.
"""

import re

_BLOCKED = "BLOCKED"


class ContentBlocked(Exception):
    """The guardrail refused the text."""

    def __init__(self, policies):
        super().__init__(", ".join(policies))
        self.policies = policies


def actions(assessments):
    """Collect (policy, detail, action) from guardrail assessments, whatever their nesting."""
    results = []
    for assessment in assessments:
        for policy, content in assessment.items():
            if not isinstance(content, dict):
                continue
            for entries in content.values():
                if not isinstance(entries, list):
                    continue
                for entry in entries:
                    if isinstance(entry, dict) and entry.get("action"):
                        detail = entry.get("name") or entry.get("type") or entry.get("match") or "?"
                        results.append((policy, detail, entry["action"]))
    return results


def _normalise(text):
    """The guardrail writes {NAME}. The rest of the application uses [NAME]."""
    return re.sub(r"\{([A-Z][A-Z_]*)\}", r"[\1]", text)


class Guardrail:
    def __init__(self, client, guardrail_id, version):
        self._client, self._id, self._version = client, guardrail_id, version

    @property
    def converse_config(self):
        return {
            "guardrailIdentifier": self._id,
            "guardrailVersion": self._version,
            "trace": "enabled",
        }

    def check(self, text, source):
        """Return (safe_text, masked_types). Raise ContentBlocked if the text is refused."""
        response = self._client.apply_guardrail(
            guardrailIdentifier=self._id,
            guardrailVersion=self._version,
            source=source,
            content=[{"text": {"text": text}}],
        )
        if response["action"] == "NONE":
            return text, []
        found = actions(response.get("assessments", []))
        blocked = sorted({f"{policy}:{detail}" for policy, detail, action in found if action == _BLOCKED})
        masked = sorted({detail for _, detail, action in found if action == "ANONYMIZED"})
        outputs = response.get("outputs") or []
        if blocked or not masked or not outputs:
            # If the reason is unclear we treat the text as blocked, never as safe.
            raise ContentBlocked(blocked or ["unspecified"])
        return _normalise(outputs[0]["text"]), masked


def read_converse_trace(response):
    """Raise ContentBlocked if a Converse call was blocked. Masking alone is allowed."""
    if response.get("stopReason") != "guardrail_intervened":
        return
    trace = response.get("trace", {}).get("guardrail", {})
    assessments = list(trace.get("inputAssessment", {}).values())
    for group in trace.get("outputAssessments", {}).values():
        assessments.extend(group)
    found = actions(assessments)
    blocked = sorted({f"{policy}:{detail}" for policy, detail, action in found if action == _BLOCKED})
    if blocked or not any(action == "ANONYMIZED" for _, _, action in found):
        raise ContentBlocked(blocked or ["unspecified"])


def normalise_placeholders(text):
    return _normalise(text)
