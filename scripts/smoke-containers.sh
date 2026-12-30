#!/usr/bin/env bash
# Build both images and test the SageMaker container contract. Needs Docker, not AWS.
# Adapted from scripts/smoke-containers.sh in the workshop repository (docs/ATTRIBUTION.md).
set -euo pipefail
cd "$(dirname "$0")/.."

work=$(cd "$(mktemp -d)" && pwd -P)
container=""
cleanup() {
  [[ -z "$container" ]] || docker stop "$container" >/dev/null 2>&1 || true
  # Files written by the container belong to root.
  docker run --rm --entrypoint rm -v "$work:/work" delivery-triage:training -rf /work/model /work/package /work/report \
    >/dev/null 2>&1 || true
  rm -rf -- "$work"
}
trap cleanup EXIT

for target in training serving; do
  docker build --platform linux/amd64 --file ml/Dockerfile --target "$target" -t "delivery-triage:$target" .
done
mkdir -p "$work/train" "$work/model" "$work/package" "$work/report"
cp data/train.csv "$work/train/"

docker run --rm --network none -e MODEL_VERSION=ci-smoke \
  -v "$work/train:/opt/ml/input/data/train:ro" -v "$work/model:/opt/ml/model" \
  -v "$work/package:/opt/ml/processing/package" delivery-triage:training \
  --package /opt/ml/processing/package/model.tar.gz
docker run --rm --network none --entrypoint python \
  -v "$work/package:/opt/ml/processing/model:ro" -v "$PWD/data:/opt/ml/processing/data:ro" \
  -v "$work/report:/opt/ml/processing/evaluation" delivery-triage:training \
  /opt/program/evaluate.py --model /opt/ml/processing/model/model.tar.gz \
  --data /opt/ml/processing/data/eval.csv --report /opt/ml/processing/evaluation/evaluation.json >/dev/null

container=$(docker run --rm -d -p 127.0.0.1::8080 -v "$work/model:/opt/ml/model:ro" delivery-triage:serving serve)
url="http://$(docker port "$container" 8080/tcp | head -n 1)"
for _ in {1..30}; do
  curl -fsS "$url/ping" >/dev/null 2>&1 && break
  sleep 1
done
answer=$(curl -fsS -H 'Content-Type: application/json' -d '{"text": "The fresh salmon was warm on arrival."}' "$url/invocations")
bad=$(curl -s -o /dev/null -w '%{http_code}' -H 'Content-Type: application/json' -d '{"text": 42}' "$url/invocations")
python3 - "$work/report/evaluation.json" "$answer" "$bad" <<'PY'
import json, sys
report, answer = json.load(open(sys.argv[1])), json.loads(sys.argv[2])
assert report["modelVersion"] == "ci-smoke", report
assert answer["modelVersion"] == "ci-smoke" and answer["category"] == "food_safety", answer
assert sys.argv[3] == "400", sys.argv[3]
print("Container contract passed:", json.dumps(answer))
PY
