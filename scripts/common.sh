# shellcheck shell=bash
# Shared by the other scripts. Source it, do not run it.
# Values already set in the environment win over config/project.env.
export AWS_PAGER=""

while IFS='=' read -r key value; do
  [[ -z "$key" || "$key" == \#* ]] && continue
  [[ -n "${!key:-}" ]] || export "$key=$value"
done < config/project.env

if [[ -z "${AWS_REGION:-}" ]]; then
  AWS_REGION="${AWS_DEFAULT_REGION:-$(aws configure get region 2>/dev/null || true)}"
fi
: "${AWS_REGION:?Set AWS_REGION, for example: export AWS_REGION=us-east-1}"
export AWS_REGION AWS_DEFAULT_REGION="$AWS_REGION"

stack_output() {
  # stack_output STACK_SUFFIX OUTPUT_KEY
  local value
  value=$(aws cloudformation describe-stacks --stack-name "$PROJECT-$1" \
    --query "Stacks[0].Outputs[?OutputKey=='$2'].OutputValue | [0]" --output text) || return
  if [[ -z "$value" || "$value" == None ]]; then
    echo "Stack $PROJECT-$1 has no output named $2." >&2
    return 1
  fi
  printf '%s\n' "$value"
}

deploy_stack() {
  # deploy_stack STACK_SUFFIX TEMPLATE [extra "aws cloudformation deploy" arguments]
  local name="$PROJECT-$1" template="$2"
  shift 2
  if ! aws cloudformation deploy --stack-name "$name" --template-file "$template" \
      --no-fail-on-empty-changeset "$@"; then
    echo "Deployment of $name failed. First failing resources:" >&2
    aws cloudformation describe-stack-events --stack-name "$name" --max-items 40 \
      --query "StackEvents[?contains(ResourceStatus, 'FAILED')].[LogicalResourceId,ResourceStatusReason]" \
      --output text >&2 || true
    return 1
  fi
}
