#!/usr/bin/env bash
# Deploy the guardrail, the Lambda function, its authenticated URL and the review queue.
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

bucket=$(stack_output bootstrap ArtifactBucket)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
# A reproducible package: the same code always gets the same checksum and file name.
code_hash=$(python3 - "$work/app.zip" <<'PY'
import hashlib, sys, zipfile
from pathlib import Path

target = Path(sys.argv[1])
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    for path in sorted([*Path("app").glob("*.py"), Path("app/prompt.txt")]):
        info = zipfile.ZipInfo(path.name, date_time=(2026, 1, 1, 0, 0, 0))
        info.external_attr = 0o644 << 16
        archive.writestr(info, path.read_bytes())
print(hashlib.sha256(target.read_bytes()).hexdigest()[:16])
PY
)
policy_hash=$(python3 -c '
import hashlib, pathlib
print(hashlib.sha256(pathlib.Path("infra/app.yaml").read_bytes()).hexdigest()[:12])')

aws s3 cp --only-show-errors "$work/app.zip" "s3://$bucket/app-code/$code_hash.zip"
deploy_stack app infra/app.yaml --parameter-overrides \
  "Project=$PROJECT" "AppRoleArn=$(stack_output bootstrap AppRoleArn)" "CodeBucket=$bucket" \
  "CodeKey=app-code/$code_hash.zip" "FoundationModelId=$FOUNDATION_MODEL_ID" \
  "GuardrailRevision=$policy_hash" "DemoSimulations=${DEMO_SIMULATIONS:-false}"

{
  echo "### Application deployed"
  echo "- Code: \`$code_hash\`, guardrail version: \`$(stack_output app GuardrailVersion)\`"
  echo "- Demo simulations allowed: \`${DEMO_SIMULATIONS:-false}\`"
} | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
