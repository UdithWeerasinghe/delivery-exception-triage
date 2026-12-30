"""AWS Lambda entry point. The function URL accepts only requests signed with AWS IAM."""

import base64
import json
import os

import boto3
from botocore.config import Config

from classifier import Classifier
from foundation_model import FoundationModel
from guardrail import Guardrail
from handover import HandoverWriter
from triage import BadRequest, Triage, parse_request

_service = None


def log(event, **fields):
    """Structured logs with ids, codes and versions. Report text is never logged."""
    print(json.dumps({"event": event, **fields}))


class ReviewQueue:
    def __init__(self, client, url):
        self._client, self._url = client, url

    def send(self, body):
        self._client.send_message(QueueUrl=self._url, MessageBody=json.dumps(body))


def _client(name, read_timeout):
    # Short timeouts and a small retry budget: a slow dependency must not block the agent.
    return boto3.client(name, config=Config(
        connect_timeout=3, read_timeout=read_timeout,
        retries={"mode": "standard", "total_max_attempts": 2},
    ))


def service():
    global _service
    if _service is None:
        bedrock = _client("bedrock-runtime", 15)
        guardrail = Guardrail(bedrock, os.environ["GUARDRAIL_ID"], os.environ["GUARDRAIL_VERSION"])
        session = boto3.Session()
        model = FoundationModel(session.get_credentials(), session.region_name, os.environ["FOUNDATION_MODEL_ID"])
        _service = Triage(
            guardrail=guardrail,
            classifier=Classifier(_client("sagemaker-runtime", 25), os.environ["ENDPOINT_NAME"]),
            writer=HandoverWriter(model, guardrail),
            queue=ReviewQueue(_client("sqs", 5), os.environ["REVIEW_QUEUE_URL"]),
            minimum_score=float(os.environ.get("MINIMUM_SCORE", "0.45")),
            log=log,
        )
    return _service


def respond(status, body, request_id):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps({**body, "requestId": request_id}),
    }


def lambda_handler(event, context):
    request_id = getattr(context, "aws_request_id", "local")
    try:
        body = event.get("body")
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body or "").decode("utf-8")
        allowed = os.environ.get("DEMO_SIMULATIONS", "false") == "true"
        case_id, message, simulate = parse_request(body, allowed)
    except (BadRequest, ValueError) as error:
        message = str(error) if isinstance(error, BadRequest) else "Body could not be decoded."
        return respond(400, {"error": message}, request_id)

    try:
        result = service().run(case_id, message, simulate)
    except Exception as error:  # Last line of defence: fail closed and leak nothing.
        log("unexpected_error", caseId=case_id, error=type(error).__name__)
        return respond(500, {"caseId": case_id, "error": "Triage failed. Handle this case manually."},
                       request_id)

    log("case_finished", caseId=case_id, status=result["status"],
        team=result["routing"]["team"], reasons=result["routing"]["reviewReasons"],
        modelVersion=(result["classification"] or {}).get("modelVersion"),
        noteSource=result["handover"]["source"])
    return respond(503 if result["status"] == "review_queue_failed" else 200, result, request_id)
