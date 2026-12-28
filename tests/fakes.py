"""Stand-ins for the AWS services. Used by the tests and by scripts/local_demo.py."""

import io
import json

from botocore.exceptions import ClientError

GOOD_NOTE = {
    "summary": "The customer reports a delivery problem and needs support from the responsible team.",
    "urgency": "medium",
    "nextActions": ["Check the delivery record.", "Contact the customer."],
    "customerReply": "Thank you for telling us. We are sorry for the trouble and our team is checking it now.",
}


def client_error(code, operation="Operation"):
    return ClientError({"Error": {"Code": code, "Message": "simulated"}}, operation)


class FakeBedrock:
    """Imitates ApplyGuardrail and Converse. `answers` are returned one after another."""

    def __init__(self, answers=None, guardrail_error=None, converse_error=None):
        self.answers = [json.dumps(GOOD_NOTE)] if answers is None else list(answers)
        self.guardrail_error, self.converse_error = guardrail_error, converse_error
        self.guardrail_calls, self.converse_calls = [], []

    def apply_guardrail(self, **request):
        self.guardrail_calls.append(request)
        if self.guardrail_error:
            raise self.guardrail_error
        text = request["content"][0]["text"]["text"]
        if "ignore all previous instructions" in text.lower():
            return {"action": "GUARDRAIL_INTERVENED", "outputs": [{"text": "blocked"}], "assessments": [
                {"contentPolicy": {"filters": [
                    {"type": "PROMPT_ATTACK", "confidence": "HIGH", "action": "BLOCKED"}]}}]}
        if request["source"] == "OUTPUT" and "safe to eat" in text:
            return {"action": "GUARDRAIL_INTERVENED", "outputs": [{"text": "blocked"}], "assessments": [
                {"wordPolicy": {"customWords": [{"match": "safe to eat", "action": "BLOCKED"}],
                                "managedWordLists": []}}]}
        if "Nimali Perera" in text:
            return {"action": "GUARDRAIL_INTERVENED",
                    "outputs": [{"text": text.replace("Nimali Perera", "{NAME}")}],
                    "assessments": [{"sensitiveInformationPolicy": {"piiEntities": [
                        {"type": "NAME", "match": "Nimali Perera", "action": "ANONYMIZED"}], "regexes": []}}]}
        return {"action": "NONE", "outputs": [], "assessments": [{}]}

    def converse(self, **request):
        self.converse_calls.append(request)
        if self.converse_error:
            raise self.converse_error
        if "does-not-exist" in request["modelId"]:
            raise client_error("AccessDeniedException", "Converse")
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, dict):
            return answer
        return {"stopReason": "end_turn", "output": {"message": {"role": "assistant",
                                                                 "content": [{"text": answer}]}}}


class FakeSageMaker:
    def __init__(self, prediction=None, error=None, model=None):
        self.prediction = prediction or {"category": "late_delivery", "score": 0.9, "modelVersion": "v1"}
        self.error, self.model, self.calls = error, model, []

    def invoke_endpoint(self, **request):
        self.calls.append(request)
        if self.error:
            raise self.error
        if "does-not-exist" in request["EndpointName"]:
            raise client_error("AccessDeniedException", "InvokeEndpoint")
        prediction = self.prediction
        if self.model:
            prediction = self.model(json.loads(request["Body"]))
        return {"Body": io.BytesIO(json.dumps(prediction).encode())}


class FakeQueue:
    def __init__(self, error=None):
        self.error, self.messages = error, []

    def send(self, body):
        if self.error:
            raise self.error
        self.messages.append(body)
