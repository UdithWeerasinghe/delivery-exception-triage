#!/usr/bin/env bash
# Show every registered model version, its approval status and which one is live.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

live=$(stack_output serving ModelPackageArn 2>/dev/null || echo none)
printf '%-8s %-24s %-22s %s\n' VERSION RELEASE APPROVAL LIVE
aws sagemaker list-model-packages --model-package-group-name "$PROJECT-registry" \
  --sort-by CreationTime --sort-order Descending \
  --query 'ModelPackageSummaryList[].ModelPackageArn' --output text | tr '\t' '\n' |
while read -r arn; do
  [[ -z "$arn" || "$arn" == None ]] && continue
  details=$(aws sagemaker describe-model-package --model-package-name "$arn" \
    --query '[CustomerMetadataProperties.ReleaseVersion,ModelApprovalStatus]' --output text </dev/null)
  IFS=$'\t' read -r release approval <<< "$details"
  printf '%-8s %-24s %-22s %s\n' "${arn##*/}" "$release" "$approval" "$([[ "$arn" == "$live" ]] && echo "<- live" || true)"
done
echo "Live package: $live"
