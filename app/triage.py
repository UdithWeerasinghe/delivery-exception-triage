"""The workflow for one case: protect, classify, route, write the note, queue for review.

Every external call can fail on its own. A failure never stops the case and never lets
unchecked text through; it moves the case to a person.
"""

import json
import re

from botocore.exceptions import BotoCoreError, ClientError

from classifier import InvalidPrediction
from foundation_model import FoundationModelError
from guardrail import ContentBlocked
import handover
from redaction import find_personal_details, redact
import routing
from validation import InvalidOutput

CASE_ID = re.compile(r"[A-Z]{2,6}-\d{3,10}")
MIN_CHARS, MAX_CHARS = 10, 2_000
SIMULATIONS = {"foundation_model_down", "classifier_down", "unsafe_output"}
DEPENDENCY_ERRORS = (BotoCoreError, ClientError, FoundationModelError)


class BadRequest(Exception):
    """The caller sent something we cannot process. The message is safe to show."""


def error_code(error):
    """A short code for logs and responses. Never includes text from the report."""
    if isinstance(error, ClientError):
        return error.response.get("Error", {}).get("Code", "ClientError")
    return error.code if isinstance(error, FoundationModelError) else type(error).__name__


def parse_request(body, simulations_allowed):
    try:
        payload = json.loads(body or "")
    except (ValueError, TypeError) as error:
        raise BadRequest("Body must be valid JSON.") from error
    if not isinstance(payload, dict):
        raise BadRequest("Body must be a JSON object.")
    case_id, message = payload.get("caseId"), payload.get("message")
    if not isinstance(case_id, str) or not CASE_ID.fullmatch(case_id):
        raise BadRequest("caseId must look like CASE-1001.")
    if not isinstance(message, str) or not MIN_CHARS <= len(message.strip()) <= MAX_CHARS:
        raise BadRequest(f"message must have {MIN_CHARS} to {MAX_CHARS} characters.")
    simulate = payload.get("simulate")
    if simulate is not None and (not simulations_allowed or simulate not in SIMULATIONS):
        raise BadRequest("simulate is not allowed or not known.")
    return case_id, message.strip(), simulate


class Triage:
    def __init__(self, *, guardrail, classifier, writer, queue, minimum_score, log):
        self._guardrail, self._classifier, self._writer = guardrail, classifier, writer
        self._queue, self._minimum_score, self._log = queue, minimum_score, log

    def run(self, case_id, message, simulate=None):
        # 1. Protect. If this step fails we stop here: unprotected text goes nowhere.
        try:
            text, safety = self._protect(message)
        except ContentBlocked as error:
            return self._stop(case_id, "input_blocked", {"blockedBy": error.policies})
        except DEPENDENCY_ERRORS as error:
            return self._stop(case_id, "privacy_check_unavailable", {"error": error_code(error)})

        # 2. Classify with our own model.
        prediction = None
        try:
            missing = "endpoint-that-does-not-exist" if simulate == "classifier_down" else None
            prediction = self._classifier.classify(text, missing)
        except (*DEPENDENCY_ERRORS, InvalidPrediction) as error:
            self._log("classifier_failed", caseId=case_id, error=error_code(error))

        # 3. Route with plain rules.
        decision = routing.route(text, prediction, self._minimum_score)
        category = prediction["category"] if prediction else None

        # 4. Write the handover note with the foundation model.
        note, note_info = self._write_note(case_id, text, category, simulate)
        at_risk = category == "food_safety" or "possible_food_safety_risk" in decision["reviewReasons"]
        note = handover.apply_safety_rules(note, at_risk)

        # 5. Give the case to a person when any rule asked for it.
        result = {
            "caseId": case_id,
            "status": "needs_review" if decision["reviewReasons"] else "routed",
            "routing": decision,
            "classification": prediction,
            "handover": {**note, **note_info},
            "safety": safety,
        }
        return self._queue_if_needed(result, text)

    def _protect(self, message):
        text, masked_locally = redact(message)
        text, masked_by_guardrail = self._guardrail.check(text, "INPUT")
        if left := find_personal_details(text):
            raise ContentBlocked([f"leftover:{kind}" for kind in left])
        return text, {"maskedDetails": sorted({*masked_locally, *masked_by_guardrail}),
                      "textSentToModels": text}

    def _write_note(self, case_id, text, category, simulate):
        try:
            if simulate == "unsafe_output":
                self._writer.check_unsafe_example()
            missing = "amazon.model-that-does-not-exist-v1:0" if simulate == "foundation_model_down" else None
            return self._writer.write(text, category, missing), {"source": "foundation_model"}
        except ContentBlocked as error:
            reason, detail = "output_blocked", error.policies
        except InvalidOutput as error:
            reason, detail = "output_rejected", error.problems
        except DEPENDENCY_ERRORS as error:
            reason, detail = "foundation_model_unavailable", [error_code(error)]
        except (KeyError, TypeError) as error:
            reason, detail = "output_rejected", [f"unexpected_format_{type(error).__name__}"]
        self._log("template_note_used", caseId=case_id, reason=reason, detail=detail)
        return handover.template_note(category), {
            "source": "template", "fallbackReason": reason, "fallbackDetail": detail,
        }

    def _stop(self, case_id, reason, detail):
        """Send the case to a person without passing its text to any other service."""
        self._log("case_stopped", caseId=case_id, reason=reason, **detail)
        result = {
            "caseId": case_id,
            "status": "needs_review",
            "routing": {"team": routing.REVIEW_TEAM, "suggestedTeam": None, "reviewReasons": [reason]},
            "classification": None,
            "handover": {**handover.template_note(None), "source": "template", "fallbackReason": reason},
            "safety": {"modelsCalled": False, **detail},
        }
        return self._queue_if_needed(result, None)

    def _queue_if_needed(self, result, redacted_text):
        result["reviewQueued"] = False
        if result["status"] == "needs_review":
            try:
                self._queue.send({
                    "caseId": result["caseId"],
                    "reviewReasons": result["routing"]["reviewReasons"],
                    "suggestedTeam": result["routing"]["suggestedTeam"],
                    "redactedReport": redacted_text,
                })
                result["reviewQueued"] = True
            except DEPENDENCY_ERRORS as error:
                # The caller must know that nobody has been informed yet.
                self._log("review_queue_failed", caseId=result["caseId"], error=error_code(error))
                result["status"] = "review_queue_failed"
        return result
