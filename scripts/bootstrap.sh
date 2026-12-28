#!/usr/bin/env bash
# One-time setup by a person with admin rights: storage, registry and all IAM roles.
# Usage: bash scripts/bootstrap.sh GITHUB_OWNER/REPOSITORY
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

repository="${1:-}"
if [[ ! "$repository" =~ ^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$ ]]; then
  echo "Usage: bash scripts/bootstrap.sh GITHUB_OWNER/REPOSITORY" >&2
  exit 2
fi

# Repositories created after 15 July 2026 send an identity that includes numeric ids.
# We trust both exact forms of this one repository, and only its main branch.
if [[ -z "${GITHUB_OWNER_ID:-}" || -z "${GITHUB_REPO_ID:-}" ]]; then
  if ! details=$(curl -fsS "https://api.github.com/repos/$repository"); then
    echo "Could not read $repository. Check the spelling. If the repository is private, set" >&2
    echo "GITHUB_OWNER_ID and GITHUB_REPO_ID first (see docs/RUNBOOK.md)." >&2
    exit 1
  fi
  # GitHub returns the correct upper and lower case, which the trust policy must match.
  read -r repository GITHUB_OWNER_ID GITHUB_REPO_ID < <(printf '%s' "$details" | python3 -c '
import json, sys
repo = json.load(sys.stdin)
print(repo["full_name"], repo["owner"]["id"], repo["id"])')
fi
owner="${repository%%/*}" name="${repository#*/}"
subjects="repo:$repository:ref:refs/heads/main"
subjects+=",repo:$owner@$GITHUB_OWNER_ID/$name@$GITHUB_REPO_ID:ref:refs/heads/main"

# The GitHub identity provider is shared by the whole account, so it may already exist.
account=$(aws sts get-caller-identity --query Account --output text)
provider="arn:aws:iam::$account:oidc-provider/token.actions.githubusercontent.com"
if audiences=$(aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$provider" \
    --query ClientIDList --output text 2>/dev/null); then
  if [[ " ${audiences//$'\t'/ } " != *" sts.amazonaws.com "* ]]; then
    aws iam add-client-id-to-open-id-connect-provider \
      --open-id-connect-provider-arn "$provider" --client-id sts.amazonaws.com
  fi
  echo "Using the existing GitHub identity provider."
else
  aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com \
    --client-id-list sts.amazonaws.com >/dev/null
  echo "Created the GitHub identity provider."
fi

deploy_stack bootstrap infra/bootstrap.yaml --capabilities CAPABILITY_IAM \
  --parameter-overrides "Project=$PROJECT" "GitHubSubjects=$subjects" \
  "FoundationModelId=$FOUNDATION_MODEL_ID" "FoundationModelBaseId=$FOUNDATION_MODEL_BASE_ID"

build_role=$(stack_output bootstrap BuildRoleArn)
deploy_role=$(stack_output bootstrap DeployRoleArn)
cat <<TEXT

Setup is complete. In GitHub open Settings > Secrets and variables > Actions > Variables
and add these three repository variables. They are identifiers, not secrets.

  AWS_REGION            $AWS_REGION
  AWS_BUILD_ROLE_ARN    $build_role
  AWS_DEPLOY_ROLE_ARN   $deploy_role
TEXT
