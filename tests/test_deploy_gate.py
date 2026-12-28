"""The deployment script must refuse anything a person has not approved."""

import os
from pathlib import Path
import stat
import subprocess

import pytest

pytestmark = pytest.mark.skipif(os.name == "nt", reason="needs a Unix shell")

ROOT = Path(__file__).resolve().parents[1]
ARN = "arn:aws:sagemaker:us-east-1:123456789012:model-package/delivery-triage-registry/7"

FAKE_AWS = r"""#!/usr/bin/env bash
echo "$*" >> "$CALLS"
case "$*" in
  "sts get-caller-identity"*) echo 123456789012 ;;
  "sagemaker describe-model-package"*)
    printf '%s\tCompleted\t%s\ts3://bucket/training-output/job/output/model.tar.gz\tv1\n' "$APPROVAL" "$IMAGE" ;;
  *ArtifactBucket*) echo bucket ;;
  *ImageRepositoryUri*) echo repo ;;
  *) exit 1 ;;
esac
"""


def deploy(tmp_path, arn=ARN, approval="Approved", image="repo@sha256:" + "a" * 64):
    fake = tmp_path / "aws"
    fake.write_text(FAKE_AWS)
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    calls = tmp_path / "calls"
    calls.touch()
    result = subprocess.run(
        ["bash", str(ROOT / "scripts" / "deploy-model.sh"), arn], capture_output=True, text=True,
        env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "AWS_REGION": "us-east-1",
             "APPROVAL": approval, "IMAGE": image, "CALLS": str(calls)})
    return result, calls.read_text()


@pytest.mark.parametrize("approval", ["PendingManualApproval", "Rejected"])
def test_unapproved_model_is_blocked(tmp_path, approval):
    result, calls = deploy(tmp_path, approval=approval)
    assert result.returncode == 3 and "BLOCKED" in result.stderr
    assert "cloudformation deploy" not in calls


def test_image_without_our_digest_is_blocked(tmp_path):
    result, calls = deploy(tmp_path, image="someone-else@sha256:" + "a" * 64)
    assert result.returncode == 3 and "cloudformation deploy" not in calls


def test_package_from_another_registry_is_refused(tmp_path):
    assert deploy(tmp_path, arn=ARN.replace("delivery-triage-registry", "other"))[0].returncode == 2


def test_approved_model_reaches_the_deployment_step(tmp_path):
    _, calls = deploy(tmp_path)
    assert "cloudformation deploy --stack-name delivery-triage-serving" in calls
