#!/usr/bin/env bash
# Build and push both images, then print their addresses pinned by digest.
# Usage: bash scripts/build-images.sh VERSION
# publish() is adapted from scripts/deploy.sh in the workshop repository (docs/ATTRIBUTION.md).
set -euo pipefail
cd "$(dirname "$0")/.."
source scripts/common.sh

version="${1:-}"
if [[ ! "$version" =~ ^[A-Za-z0-9][A-Za-z0-9._-]{0,60}$ ]]; then
  echo "Usage: bash scripts/build-images.sh VERSION" >&2
  exit 2
fi
repository=$(stack_output bootstrap ImageRepositoryUri)
aws ecr get-login-password | docker login --username AWS --password-stdin "${repository%%/*}" >&2

publish() {
  local target="$1" tag="$1-$version" details digest media_type
  # SageMaker needs a single-platform image in Docker manifest format.
  docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
    --file ml/Dockerfile --target "$target" --tag "$repository:$tag" \
    --output type=registry,oci-mediatypes=false . >&2
  details=$(aws ecr describe-images --repository-name "${repository#*/}" --image-ids "imageTag=$tag" \
    --query 'imageDetails[0].[imageDigest,imageManifestMediaType]' --output text)
  IFS=$'\t' read -r digest media_type <<< "$details"
  if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ||
        "$media_type" != application/vnd.docker.distribution.manifest.v2+json ]]; then
    echo "Unexpected image format for $tag: $digest $media_type" >&2
    return 1
  fi
  printf '%s@%s\n' "$repository" "$digest"
}

training=$(publish training)
serving=$(publish serving)
printf 'training_image=%s\nserving_image=%s\n' "$training" "$serving" |
  tee -a "${GITHUB_OUTPUT:-/dev/null}"
