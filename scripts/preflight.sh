#!/usr/bin/env bash
# Check the account before spending time: identity, SageMaker quotas and Bedrock access.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
# The SageMaker quota list has many pages. Slow down and retry when AWS limits the request rate.
export AWS_RETRY_MODE=adaptive AWS_MAX_ATTEMPTS=15

failed=0
echo "Region:  $AWS_REGION"
echo "Account: $(aws sts get-caller-identity --query Account --output text)"
identity=$(aws sts get-caller-identity --query Arn --output text)
if [[ "$identity" == *:root ]]; then
  echo "WARN  You are signed in as the root user. Use an IAM administrator user instead."
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
if ! python3 -c 'import boto3' 2>/dev/null; then
  echo "FAIL  Python package boto3 is missing. Run: pip3 install --user boto3"
  failed=1
fi
echo "Reading SageMaker quotas (this takes up to a minute)..."
aws service-quotas list-aws-default-service-quotas --service-code sagemaker --output json \
  --query 'Quotas[].[QuotaName,Value]' > "$work/default.json"
aws service-quotas list-service-quotas --service-code sagemaker --output json \
  --query 'Quotas[].[QuotaName,Value]' > "$work/applied.json"

quota() {
  # quota NEEDED "Exact quota name". An applied value replaces the AWS default.
  local value
  value=$(python3 -c '
import json, sys
values = {**dict(json.load(open(sys.argv[1]))), **dict(json.load(open(sys.argv[2])))}
print(int(values.get(sys.argv[3], 0)))' "$work/default.json" "$work/applied.json" "$2")
  if (( value >= $1 )); then
    echo "OK    $2: $value"
  else
    echo "FAIL  $2: $value (need $1)"
    failed=1
  fi
}

if [[ "$TRAINING_JOB_TYPE" == processing ]]; then
  echo "INFO  Training runs as a processing job, so no training job quota is needed."
elif [[ "$TRAINING_USE_SPOT" == true ]]; then
  quota 1 "$TRAINING_INSTANCE_TYPE for spot training job usage"
else
  quota 1 "$TRAINING_INSTANCE_TYPE for training job usage"
fi
quota 1 "$PROCESSING_INSTANCE_TYPE for processing job usage"
if [[ "$SERVING_MODE" == serverless ]]; then
  quota 1 "Maximum number of serverless endpoints"
  quota 2 "Maximum total concurrency that can be allocated across all serverless endpoints"
else
  quota 1 "$REALTIME_INSTANCE_TYPE for endpoint usage"
fi

# The same code that the application uses, so this also tests the request format.
if answer=$(PYTHONPATH=app python3 -c '
import os, boto3
from foundation_model import FoundationModel
session = boto3.Session()
model = FoundationModel(session.get_credentials(), os.environ["AWS_REGION"], os.environ["FOUNDATION_MODEL_ID"])
print(model.complete("You are a test.", "Reply with the word ready."))' 2>&1); then
  echo "OK    Bedrock $FOUNDATION_MODEL_ID answered: $answer"
else
  echo "FAIL  Bedrock $FOUNDATION_MODEL_ID: $answer"
  failed=1
fi

if [[ "$failed" == 0 ]]; then
  echo "Preflight passed."
else
  echo "Preflight found a problem. See the Troubleshooting table in docs/RUNBOOK.md." >&2
fi
exit "$failed"
