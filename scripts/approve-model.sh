#!/usr/bin/env bash
# Human review step: show the evaluation evidence, then record the decision with a reason.
# Usage: bash scripts/approve-model.sh VERSION_NUMBER "reason" [Approved|Rejected]
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

number="${1:-}" reason="${2:-}" decision="${3:-Approved}"
if [[ ! "$number" =~ ^[1-9][0-9]*$ || ${#reason} -lt 10 || ! "$decision" =~ ^(Approved|Rejected)$ ]]; then
  echo 'Usage: bash scripts/approve-model.sh VERSION_NUMBER "reason (10+ characters)" [Approved|Rejected]' >&2
  exit 2
fi
account=$(aws sts get-caller-identity --query Account --output text)
arn="arn:aws:sagemaker:$AWS_REGION:$account:model-package/$PROJECT-registry/$number"

report=$(aws sagemaker describe-model-package --model-package-name "$arn" \
  --query 'ModelMetrics.ModelQuality.Statistics.S3Uri' --output text)
echo "Evaluation evidence for registry version $number:"
aws s3 cp "$report" - | python3 -c '
import json, sys
report = json.load(sys.stdin)
print("  release              ", report["modelVersion"])
for name, metric in report["multiclass_classification_metrics"].items():
    value = metric["value"]
    print(f"  {name:<21} {value:.3f}")'

aws sagemaker update-model-package --model-package-arn "$arn" \
  --model-approval-status "$decision" --approval-description "$reason" >/dev/null
aws sagemaker describe-model-package --model-package-name "$arn" --output table \
  --query '{Package:ModelPackageArn,Release:CustomerMetadataProperties.ReleaseVersion,Status:ModelApprovalStatus,Reason:ApprovalDescription,Changed:LastModifiedTime}'
echo "Next: run the GitHub workflow 'Deploy approved model' with this value:"
echo "  $arn"
