# Evidence

Marks follow the assessment rubric. Crop or cover your email address and account name in every screenshot. Use only the example reports from `events/`.

**Demonstration video:** _add link_

## A. Model deployment and inference (50)

| Criterion | Marks | Evidence | File or link |
|---|---|---|---|
| Automated cloud ML pipeline | 10 | Successful run of workflow 2 with its summary | [run 52848881479](https://github.com/UdithWeerasinghe/delivery-exception-triage/actions/runs/52848881479) |
| | | SageMaker pipeline graph or execution steps | [01-pipeline.png](01-pipeline.png) |
| Registration gate and failure test | 10 | Local test: `python ml/local_release_test.py --data data/train_degraded.csv` | [02-local-gate-failure.txt](02-local-gate-failure.txt) |
| | | Cloud drill: workflow 2 with `train_degraded.csv`, rejected | [run 52850029542](https://github.com/UdithWeerasinghe/delivery-exception-triage/actions/runs/52850029542) |
| | | Criteria | [config/gate.json](../../config/gate.json) |
| Registry, versioning and approval | 10 | `list-releases.sh` with at least two versions | [03-registry.png](03-registry.png) |
| | | `approve-model.sh` with metrics and reason | [04-approval.png](04-approval.png) |
| | | Workflow 3 refuses an unapproved version | [run 52850034368](https://github.com/UdithWeerasinghe/delivery-exception-triage/actions/runs/52850034368), [05-unapproved-blocked.png](05-unapproved-blocked.png) |
| Separate CI/CD deployment workflow | 10 | Successful run of workflow 3 with its summary | [run 52853433974](https://github.com/UdithWeerasinghe/delivery-exception-triage/actions/runs/52853433974) |
| | | Configuration | [deploy-model.yml](../../.github/workflows/deploy-model.yml) |
| Authenticated inference and verification | 7 | `verify_endpoint.py`: live version, five answers, HTTP 403 without credentials | [06-verified-inference.png](06-verified-inference.png) |
| Rollback strategy and verification | 3 | Written procedure | [ROLLBACK.md](../ROLLBACK.md) |
| | | Rollback target in the deployment summary of version 2 | [run 52860196534](https://github.com/UdithWeerasinghe/delivery-exception-triage/actions/runs/52860196534), [07-rollback-target.png](07-rollback-target.png) |
| | | Real rollback from version 2 to version 1, verified | [run 52864732212](https://github.com/UdithWeerasinghe/delivery-exception-triage/actions/runs/52864732212) |

## B. Foundation model integration (40)

| Criterion | Marks | Evidence | File or link |
|---|---|---|---|
| Managed model and relevance | 10 | `call_app.py events/01-late-delivery.json`, `source: foundation_model` | [08-foundation-model.png](08-foundation-model.png) |
| Output validation | 8 | Rules and tests | [validation.py](../../app/validation.py), [test_validation.py](../../tests/test_validation.py) |
| Sensitive data protection | 8 | `call_app.py events/02-food-safety-with-pii.json`, masked text | [09-masked-details.png](09-masked-details.png) |
| | | Review queue and logs without personal details | [10-queue-and-logs.png](10-queue-and-logs.png) |
| Output safety and guardrails | 8 | `--simulate unsafe_output`, stopped by the guardrail and by our rules | [11-unsafe-output.png](11-unsafe-output.png) |
| | | `events/04-prompt-attack.json`, blocked | [12-prompt-attack.png](12-prompt-attack.png) |
| Dependency failure handling | 6 | `--simulate foundation_model_down` and `--simulate classifier_down` | [13-failures.png](13-failures.png) |

## C. Documentation and reproducibility (10)

| Criterion | Marks | Evidence |
|---|---|---|
| Architecture diagram | 3 | [architecture.png](../architecture.png) |
| Repository, configuration, instructions | 3 | [README](../../README.md), [RUNBOOK](../RUNBOOK.md) |
| Demonstration and evidence | 4 | Video link above and this page |

## Cleanup

`bash scripts/cleanup.sh --yes`, last lines: `14-cleanup.png`
