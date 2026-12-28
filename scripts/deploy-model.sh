#!/usr/bin/env bash
# Deploy one approved registry version and prove that it is the version answering requests.
# Usage: bash scripts/deploy-model.sh MODEL_PACKAGE_ARN
# Rollback uses the same command with the ARN of an earlier approved version.
# Adapted from scripts/deploy-approved.sh in the workshop repository (docs/ATTRIBUTION.md).
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

arn="${1:-}"
account=$(aws sts get-caller-identity --query Account --output text)
number="${arn##*/}"
if [[ ! "$number" =~ ^[1-9][0-9]*$ ||
      "$arn" != "arn:aws:sagemaker:$AWS_REGION:$account:model-package/$PROJECT-registry/$number" ]]; then
  echo "Use a versioned package ARN from $PROJECT-registry in this account and Region." >&2
  exit 2
fi

details=$(aws sagemaker describe-model-package --model-package-name "$arn" --output text \
  --query '[ModelApprovalStatus,ModelPackageStatus,InferenceSpecification.Containers[0].Image,InferenceSpecification.Containers[0].ModelDataUrl,CustomerMetadataProperties.ReleaseVersion]')
IFS=$'\t' read -r approval status image model_data release <<< "$details"
if [[ "$approval" != Approved || "$status" != Completed ]]; then
  echo "BLOCKED: only Approved and Completed packages can be deployed." >&2
  echo "Found approval=$approval, status=$status for registry version $number." >&2
  exit 3
fi

# The package must point to our own bucket and to our own image, pinned by digest.
bucket=$(stack_output bootstrap ArtifactBucket)
repository=$(stack_output bootstrap ImageRepositoryUri)
if [[ "$model_data" != "s3://$bucket/training-output/"*/model.tar.gz ||
      ! "$image" =~ ^"$repository"@sha256:[0-9a-f]{64}$ ]]; then
  echo "BLOCKED: the package points to assets outside this project." >&2
  exit 3
fi

previous=$(stack_output serving ModelPackageArn 2>/dev/null || echo none)
echo "Deploying $release (registry version $number). Previous package: $previous"
deploy_stack serving infra/serving.yaml --parameter-overrides \
  "Project=$PROJECT" "ModelPackageArn=$arn" "ReleaseVersion=$release" "ImageUri=$image" \
  "ModelDataUrl=$model_data" "ServingRoleArn=$(stack_output bootstrap ServingRoleArn)" \
  "ServingMode=$SERVING_MODE" "InstanceType=$REALTIME_INSTANCE_TYPE"

if ! python3 scripts/verify_endpoint.py --endpoint "$PROJECT-classifier" --expect-version "$release"; then
  echo "VERIFICATION FAILED. Roll back by running this workflow with: $previous" >&2
  exit 1
fi

{
  echo "### Deployment verified"
  echo "- Live release: \`$release\` (registry version $number)"
  echo "- Live package: \`$arn\`"
  echo "- Rollback target (previous package): \`$previous\`"
} | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
