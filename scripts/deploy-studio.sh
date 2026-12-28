#!/usr/bin/env bash
# Optional: create a small SageMaker Studio domain to view the pipeline graph for screenshots.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh
deploy_stack studio infra/studio.yaml --capabilities CAPABILITY_IAM \
  --parameter-overrides "Project=$PROJECT" "ArtifactBucket=$(stack_output bootstrap ArtifactBucket)"
echo "Open SageMaker AI > Domains > $PROJECT-studio > User profiles > reviewer > Launch > Studio."
