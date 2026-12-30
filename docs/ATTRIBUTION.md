# Attribution

## Reused workshop code

Both workshop repositories are published under the MIT License. The licence texts are in [THIRD_PARTY_LICENSES.txt](../THIRD_PARTY_LICENSES.txt).

- **S** = [rav94/sagemaker-ai-signal-to-action-workshop](https://github.com/rav94/sagemaker-ai-signal-to-action-workshop), Copyright (c) 2026 Ravindu Fernando
- **B** = [rav94/ai-signal-insight-action-workshop](https://github.com/rav94/ai-signal-insight-action-workshop), Copyright (c) 2026 Emojot Inc.

| File here | Based on | What changed |
|---|---|---|
| `ml/train.py`, `ml/evaluate.py` | S `src/train.py`, `src/evaluate.py` | New categories and data, character features, extra weight for food safety errors, separate evaluation file, more metrics |
| `ml/serve.py` | S `src/serve.py` | Shorter, new request format, no request logging |
| `ml/Dockerfile`, `scripts/smoke-containers.sh` | S files with the same names | New files and checks |
| `pipeline/definition.py` | S `scripts/pipeline-definition.py` | Four gate criteria read from one file, training in a processing job or a spot training job, training data parameter for the rejection drill |
| `scripts/build-images.sh` | S `scripts/deploy.sh` (image publishing) | Runs in GitHub Actions, passes digests to the pipeline |
| `scripts/deploy-model.sh` | S `scripts/deploy-approved.sh` | Serverless endpoint, asset checks, golden cases, rollback target in the summary. The blue/green drill was removed. |
| `infra/bootstrap.yaml` | S `bootstrap.yaml`, `pipeline.yaml`, `github-deploy-iam.yaml` | All IAM in one stack, separate build role, application role, explicit deny on model approval |
| `infra/serving.yaml` | S `template.yaml` | Serverless option, release metadata for audit |
| `infra/studio.yaml` | S `studio.yaml` | Renamed only |
| `app/validation.py` (`parse`) | B `src/analyze/app.py` (`parse_model_json`) | Simplified |
| `infra/app.yaml` (guardrail) | B `template.yaml` (guardrail) | Masks details instead of blocking them, prompt attack filter, output rules for food safety and compensation |

## New in this project

- Use case, synthetic data generator, labelling rule and failing dataset
- Release criteria and one gate shared by the local test and the cloud (`config/gate.json`, `ml/gate.py`, `ml/local_release_test.py`)
- `pipeline/run_pipeline.py`, including the cloud drill that expects a rejection
- The whole triage application in `app/`, except the parts listed above
- Human approval script, endpoint verification with an anonymous request, cleanup script
- All four GitHub workflows and all tests

## AI assistance

Claude (Anthropic) was used to draft code, tests and documentation for this project.
