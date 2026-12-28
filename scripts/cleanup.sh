#!/usr/bin/env bash
# Delete everything this project created in the account, in the right order.
# Usage: bash scripts/cleanup.sh          shows what would be deleted
#        bash scripts/cleanup.sh --yes    deletes it. This cannot be undone.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

account=$(aws sts get-caller-identity --query Account --output text)
echo "Account $account, Region $AWS_REGION. Stacks: $PROJECT-studio, -app, -serving, -bootstrap,"
echo "the pipeline $PROJECT-pipeline, all versions in $PROJECT-registry, the bucket and the images."
if [[ "${1:-}" != --yes ]]; then
  echo "Nothing was deleted. Save your evidence first, then run again with --yes."
  exit 0
fi

delete_stack() {
  aws cloudformation delete-stack --stack-name "$PROJECT-$1"
  aws cloudformation wait stack-delete-complete --stack-name "$PROJECT-$1"
  echo "Deleted $PROJECT-$1"
}

delete_stack app
delete_stack serving
delete_stack studio
aws sagemaker delete-pipeline --pipeline-name "$PROJECT-pipeline" \
  --client-request-token "$(python3 -c 'import uuid; print(uuid.uuid4())')" >/dev/null 2>&1 &&
  echo "Deleted $PROJECT-pipeline" || echo "No pipeline to delete"

for arn in $(aws sagemaker list-model-packages --model-package-group-name "$PROJECT-registry" \
    --query 'ModelPackageSummaryList[].ModelPackageArn' --output text 2>/dev/null || true); do
  [[ "$arn" == None ]] && continue
  aws sagemaker delete-model-package --model-package-name "$arn"
  echo "Deleted $arn"
done
if bucket=$(stack_output bootstrap ArtifactBucket 2>/dev/null); then
  aws s3 rm "s3://$bucket" --recursive --only-show-errors
fi
delete_stack bootstrap

echo "Check that nothing is left (both lists should be empty):"
aws sagemaker list-endpoints --name-contains "$PROJECT" --query 'Endpoints[].EndpointName'
aws cloudformation list-stacks --stack-status-filter CREATE_COMPLETE UPDATE_COMPLETE DELETE_FAILED \
  --query "StackSummaries[?starts_with(StackName, '$PROJECT-')].StackName"
echo "The account-wide GitHub identity provider was kept because other projects may use it."
