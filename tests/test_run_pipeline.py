"""Follow one pipeline run with a stand-in for SageMaker."""

import io
import json
import sys

import pytest

import run_pipeline

GOOD = {"food_safety_recall": 0.95, "macro_f1": 0.96, "minimum_class_recall": 0.9, "food_safety_support": 40}
BAD = {**GOOD, "food_safety_recall": 0.225}


class FakeAws:
    """Answers the calls of all three clients that run_pipeline.py uses."""

    def __init__(self, metrics, registered):
        self.metrics, self.registered, self.started, self.pipeline = metrics, registered, None, None

    def describe_stacks(self, **_):
        names = ("ArtifactBucket", "JobRoleArn", "PipelineRoleArn", "ModelPackageGroup")
        return {"Stacks": [{"Outputs": [{"OutputKey": name, "OutputValue": name.lower()} for name in names]}]}

    def put_object(self, **_):
        pass

    def get_object(self, **_):
        report = {"multiclass_classification_metrics": {k: {"value": v} for k, v in self.metrics.items()}}
        return {"Body": io.BytesIO(json.dumps(report).encode())}

    def describe_pipeline(self, **_):
        pass

    def update_pipeline(self, **request):
        self.pipeline = json.loads(request["PipelineDefinition"])

    def start_pipeline_execution(self, **request):
        self.started = request
        return {"PipelineExecutionArn": "arn:pipeline/execution/abc"}

    def describe_pipeline_execution(self, **_):
        return {"PipelineExecutionStatus": "Succeeded" if self.registered else "Failed"}

    def list_pipeline_execution_steps(self, **_):
        last = ({"StepName": "RegisterCandidate", "StepStatus": "Succeeded",
                 "Metadata": {"RegisterModel": {"Arn": "arn:model-package/registry/1"}}}
                if self.registered else {"StepName": "RejectBelowGate", "StepStatus": "Failed"})
        return {"PipelineExecutionSteps": [{"StepName": "EvaluateModel", "StepStatus": "Succeeded"}, last]}


def run(monkeypatch, aws, *arguments):
    monkeypatch.setattr(run_pipeline.boto3, "client", lambda _: aws)
    monkeypatch.setattr(sys, "argv", ["run_pipeline.py", "--version", "v1", "--training-image", "t",
                                      "--serving-image", "s", *arguments])
    run_pipeline.main()


def test_successful_run_reports_the_package(monkeypatch, capsys):
    aws = FakeAws(GOOD, registered=True)
    run(monkeypatch, aws)
    assert "arn:model-package/registry/1" in capsys.readouterr().out
    assert aws.started["PipelineParameters"][0]["Value"].endswith("/train.csv")


def test_rejected_model_fails_a_normal_run(monkeypatch):
    with pytest.raises(SystemExit) as error:
        run(monkeypatch, FakeAws(BAD, registered=False))
    assert error.value.code


def test_rejection_drill_succeeds_only_when_the_model_was_rejected(monkeypatch, capsys):
    aws = FakeAws(BAD, registered=False)
    run(monkeypatch, aws, "--training-data", "train_degraded.csv", "--expect-rejection")
    assert "refused to register" in capsys.readouterr().out
    assert aws.started["PipelineParameters"][0]["Value"].endswith("/train_degraded.csv")
    with pytest.raises(SystemExit):
        run(monkeypatch, FakeAws(GOOD, registered=True), "--expect-rejection")
