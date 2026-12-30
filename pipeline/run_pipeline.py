"""Create or update the SageMaker pipeline, start it, and wait for the result.

Used by .github/workflows/model-build.yml. It also runs from AWS CloudShell:

  python3 pipeline/run_pipeline.py --version v1 --training-image URI --serving-image URI

Add --training-data train_degraded.csv --expect-rejection to prove in the cloud that the
gate stops a bad model. That run succeeds only if the pipeline refused to register it.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ml"), str(ROOT / "pipeline")]

import definition  # noqa: E402
import gate  # noqa: E402


def project_settings():
    settings = {}
    for line in (ROOT / "config" / "project.env").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            settings[key] = os.environ.get(key, value)
    return settings


def stack_outputs(cloudformation, name):
    stack = cloudformation.describe_stacks(StackName=name)["Stacks"][0]
    return {item["OutputKey"]: item["OutputValue"] for item in stack["Outputs"]}


def upload(s3, bucket, path):
    """Store data under its own checksum, so a data version can never be overwritten."""
    body = path.read_bytes()
    key = f"training-data/{hashlib.sha256(body).hexdigest()}/{path.name}"
    s3.put_object(Bucket=bucket, Key=key, Body=body)
    return f"s3://{bucket}/{key}"


def upsert(sagemaker, name, role, text, project):
    request = {"PipelineName": name, "PipelineDefinition": text, "RoleArn": role}
    try:
        sagemaker.describe_pipeline(PipelineName=name)
    except ClientError as error:
        if error.response["Error"]["Code"] not in {"ResourceNotFound", "ValidationException"}:
            raise
        sagemaker.create_pipeline(**request, ClientRequestToken=hashlib.sha256(text.encode()).hexdigest(),
                                  Tags=[{"Key": "Project", "Value": project}])
        return "created"
    sagemaker.update_pipeline(**request)
    return "updated"


def wait(sagemaker, execution, timeout=5400):
    seen, deadline = {}, time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = sagemaker.describe_pipeline_execution(PipelineExecutionArn=execution)
        steps = sagemaker.list_pipeline_execution_steps(
            PipelineExecutionArn=execution, SortOrder="Ascending")["PipelineExecutionSteps"]
        for step in steps:
            if seen.get(step["StepName"]) != step["StepStatus"]:
                seen[step["StepName"]] = step["StepStatus"]
                reason = f" ({step['FailureReason']})" if step.get("FailureReason") else ""
                print(f"  {step['StepName']:<20} {step['StepStatus']}{reason}", flush=True)
        if status["PipelineExecutionStatus"] in {"Succeeded", "Failed", "Stopped"}:
            return status["PipelineExecutionStatus"], {step["StepName"]: step for step in steps}
        time.sleep(15)
    raise SystemExit("Timed out while waiting. The execution may still be running in SageMaker.")


def read_report(s3, bucket, execution):
    key = f"evaluation-output/{execution.rsplit('/', 1)[-1]}/evaluation.json"
    return json.loads(s3.get_object(Bucket=bucket, Key=key)["Body"].read())


def summary(lines):
    text = "\n".join(lines)
    print(f"\n{text}")
    if target := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(target, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", required=True)
    parser.add_argument("--commit", default="manual")
    parser.add_argument("--training-image", required=True)
    parser.add_argument("--serving-image", required=True)
    parser.add_argument("--training-data", default="train.csv",
                        choices=["train.csv", "train_degraded.csv"])
    parser.add_argument("--expect-rejection", action="store_true")
    args = parser.parse_args()

    settings = project_settings()
    project = settings["PROJECT"]
    sagemaker, s3 = boto3.client("sagemaker"), boto3.client("s3")
    outputs = stack_outputs(boto3.client("cloudformation"), f"{project}-bootstrap")
    bucket = outputs["ArtifactBucket"]

    train_uri = upload(s3, bucket, ROOT / "data" / "train.csv")
    eval_uri = upload(s3, bucket, ROOT / "data" / "eval.csv")
    selected_uri = train_uri
    if args.training_data != "train.csv":
        selected_uri = upload(s3, bucket, ROOT / "data" / args.training_data)

    limits = gate.thresholds()
    body = definition.build(
        bucket=bucket, train_uri=train_uri, eval_uri=eval_uri,
        training_image=args.training_image, serving_image=args.serving_image,
        job_role=outputs["JobRoleArn"], package_group=outputs["ModelPackageGroup"],
        version=args.version, commit=args.commit, criteria=gate.CRITERIA, limits=limits,
        training_instance=settings["TRAINING_INSTANCE_TYPE"],
        use_spot=settings["TRAINING_USE_SPOT"].lower() == "true",
        processing_instance=settings["PROCESSING_INSTANCE_TYPE"],
        train_as_processing=settings["TRAINING_JOB_TYPE"] == "processing",
    )
    name = f"{project}-pipeline"
    action = upsert(sagemaker, name, outputs["PipelineRoleArn"], json.dumps(body), project)
    print(f"Pipeline {name} {action}")

    execution = sagemaker.start_pipeline_execution(
        PipelineName=name,
        PipelineExecutionDescription=f"{args.version} trained on {args.training_data}",
        PipelineParameters=[{"Name": "TrainingDataUri", "Value": selected_uri}],
    )["PipelineExecutionArn"]
    print(f"Execution {execution}")

    status, steps = wait(sagemaker, execution)
    lines = [f"### SageMaker pipeline: {status}", "", f"- Version: `{args.version}`",
             f"- Training data: `{args.training_data}`", f"- Execution: `{execution}`"]
    if steps.get("EvaluateModel", {}).get("StepStatus") == "Succeeded":
        metrics = read_report(s3, bucket, execution)["multiclass_classification_metrics"]
        lines += ["", "| Criterion | Result | Required | Verdict |", "|---|---|---|---|"]
        for metric, limit_name in gate.CRITERIA.items():
            value, limit = metrics[metric]["value"], limits[limit_name]
            verdict = "pass" if value >= limit else "FAIL"
            lines.append(f"| {metric} | {value:.3f} | {limit} | {verdict} |")

    package = steps.get("RegisterCandidate", {}).get("Metadata", {}).get("RegisterModel", {}).get("Arn")
    rejected = "RejectBelowGate" in steps and not package
    if package:
        lines += ["", f"Registered as **PendingManualApproval**: `{package}`"]
    elif rejected:
        lines += ["", "**Rejected by the quality gate. No model package was created.**"]
    summary(lines)

    if args.expect_rejection:
        if not rejected:
            raise SystemExit("Expected the gate to reject this model, but it did not.")
        print("Verified: the cloud pipeline refused to register the bad model.")
    elif status != "Succeeded" or not package:
        raise SystemExit("The pipeline did not register a model.")


if __name__ == "__main__":
    main()
