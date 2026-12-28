"""Check our requests against the official AWS service models. No network is used."""

import io
import json

import boto3
from botocore.stub import ANY, Stubber
from botocore.validate import ParamValidator

import definition
import gate
from classifier import Classifier
from fakes import GOOD_NOTE
from guardrail import Guardrail
from handover import HandoverWriter


def test_apply_guardrail_request_and_response():
    client = boto3.client("bedrock-runtime")
    with Stubber(client) as stub:
        stub.add_response("apply_guardrail", {
            "usage": {"topicPolicyUnits": 1, "contentPolicyUnits": 1, "wordPolicyUnits": 1,
                      "sensitiveInformationPolicyUnits": 1, "sensitiveInformationPolicyFreeUnits": 0,
                      "contextualGroundingPolicyUnits": 0},
            "action": "GUARDRAIL_INTERVENED",
            "outputs": [{"text": "I am {NAME}"}],
            "assessments": [{"sensitiveInformationPolicy": {
                "piiEntities": [{"match": "Kamal", "type": "NAME", "action": "ANONYMIZED"}], "regexes": []}}],
        }, {"guardrailIdentifier": "abc123", "guardrailVersion": "1", "source": "INPUT",
            "content": [{"text": {"text": "I am Kamal"}}]})
        assert Guardrail(client, "abc123", "1").check("I am Kamal", "INPUT") == ("I am [NAME]", ["NAME"])


def test_converse_request_and_response():
    client = boto3.client("bedrock-runtime")
    with Stubber(client) as stub:
        stub.add_response("converse", {
            "output": {"message": {"role": "assistant", "content": [{"text": json.dumps(GOOD_NOTE)}]}},
            "stopReason": "end_turn",
            "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
            "metrics": {"latencyMs": 1},
        }, {"modelId": "model-1", "system": ANY, "messages": ANY, "inferenceConfig": ANY,
            "guardrailConfig": {"guardrailIdentifier": "abc123", "guardrailVersion": "1", "trace": "enabled"}})
        writer = HandoverWriter(client, "model-1", Guardrail(client, "abc123", "1"))
        assert writer.write("The truck is late.", "late_delivery") == GOOD_NOTE


def test_invoke_endpoint_request_and_response():
    client = boto3.client("sagemaker-runtime")
    answer = {"category": "late_delivery", "score": 0.8, "modelVersion": "v1"}
    with Stubber(client) as stub:
        stub.add_response("invoke_endpoint", {"Body": io.BytesIO(json.dumps(answer).encode())}, {
            "EndpointName": "classifier", "ContentType": "application/json",
            "Accept": "application/json", "Body": b'{"text": "late"}'})
        assert Classifier(client, "classifier").classify("late") == answer


def pipeline(**changes):
    values = dict(
        bucket="bucket", train_uri="s3://bucket/train.csv", eval_uri="s3://bucket/eval.csv",
        training_image="training", serving_image="serving", job_role="arn:aws:iam::123456789012:role/job", package_group="group",
        version="v1", commit="abc", criteria=gate.CRITERIA, limits=gate.thresholds(),
        training_instance="ml.m5.large", use_spot=True, processing_instance="ml.t3.medium")
    return definition.build(**{**values, **changes})


def test_pipeline_registers_only_behind_the_gate():
    train, evaluate, condition = pipeline()["Steps"]
    assert [step["Name"] for step in (train, evaluate)] == ["TrainModel", "EvaluateModel"]
    arguments = condition["Arguments"]
    assert [step["Type"] for step in arguments["IfSteps"]] == ["RegisterModel"]
    assert [step["Type"] for step in arguments["ElseSteps"]] == ["Fail"]
    assert arguments["IfSteps"][0]["Arguments"]["ModelApprovalStatus"] == "PendingManualApproval"


def test_cloud_gate_uses_the_same_thresholds_as_the_local_gate():
    conditions = pipeline()["Steps"][2]["Arguments"]["Conditions"]
    cloud = {item["LeftValue"]["Std:JsonGet"]["Path"].split(".")[1]: item["RightValue"] for item in conditions}
    limits = gate.thresholds()
    assert cloud == {metric: limits[name] for metric, name in gate.CRITERIA.items()}


def test_training_and_processing_arguments_match_the_sagemaker_api():
    """Replace pipeline references with sample text, then validate with the real API model."""
    def resolve(value):
        if isinstance(value, dict):
            if set(value) & {"Get", "Std:Join"}:
                return "s3://bucket/key"
            return {key: resolve(item) for key, item in value.items()}
        return [resolve(item) for item in value] if isinstance(value, list) else value

    client = boto3.client("sagemaker")
    train, evaluate, condition = pipeline()["Steps"]
    register = condition["Arguments"]["IfSteps"][0]["Arguments"]
    for operation, arguments, extra in (
        ("CreateTrainingJob", train["Arguments"], {"TrainingJobName": "job"}),
        ("CreateProcessingJob", evaluate["Arguments"], {"ProcessingJobName": "job"}),
        ("CreateModelPackage", register, {}),
    ):
        model = client.meta.service_model.operation_model(operation)
        report = ParamValidator().validate({**resolve(arguments), **extra}, model.input_shape)
        assert not report.has_errors(), f"{operation}: {report.generate_report()}"
