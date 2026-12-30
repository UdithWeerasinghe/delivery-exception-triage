# Delivery exception triage

A prototype for the support desk of a food distribution company. Drivers and restaurants report delivery problems in free text. The prototype

1. masks personal details,
2. predicts the type of problem with a **custom model** on Amazon SageMaker AI,
3. routes the case to the right team with fixed rules, and
4. writes a short handover note with a **managed foundation model** (OpenAI gpt-oss-20b, hosted by Amazon Bedrock).

All data is synthetic. All names, phone numbers and identity numbers in the examples are invented.

**Main failure scenario:** a report about warm chicken is classified as a simple late delivery, nobody holds the stock, and unsafe food is served. The quality gate, the routing rules and the fallbacks are designed around this case.

![Architecture](docs/architecture.png)

## Documents

| Document | Content |
|---|---|
| [Technical decision note](docs/technical-decision-note.pdf) | One page: architecture, release criteria, safety controls, failure handling, rollback |
| [Runbook](docs/RUNBOOK.md) | Setup and execution from an empty AWS account to cleanup |
| [Rollback](docs/ROLLBACK.md) | How to return to an earlier approved version and prove it |
| [Evidence](docs/evidence/README.md) | Screenshots and logs, listed by marking criterion |
| [Attribution](docs/ATTRIBUTION.md) | Reused workshop code, new work and AI assistance |

## Try it locally, without AWS

Needs Python 3.13.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

python -m pytest                                                # all tests
python ml/local_release_test.py                                 # good model: gate passes
python ml/local_release_test.py --data data/train_degraded.csv  # bad model: gate fails, exit code 1
python scripts/local_demo.py                                    # full workflow with stand-ins for Bedrock
```

## Model release

| Step | Where | Who |
|---|---|---|
| Tests, gate test, container test | [ci.yml](.github/workflows/ci.yml) | automatic |
| Train, evaluate, gate, register | [model-build.yml](.github/workflows/model-build.yml) starts the [SageMaker pipeline](pipeline/definition.py) | automatic |
| Approve or reject | [approve-model.sh](scripts/approve-model.sh) | a person, with a recorded reason |
| Deploy and verify | [deploy-model.yml](.github/workflows/deploy-model.yml) | started by a person, refuses unapproved versions |

The gate criteria are defined once, in [config/gate.json](config/gate.json). The local test and the cloud pipeline both read this file.

| Criterion | Required | Current model | Model trained on mislabelled data |
|---|---|---|---|
| Food safety recall | at least 0.90 | 0.950 | **0.225** |
| Macro F1 | at least 0.80 | 0.965 | **0.743** |
| Lowest recall of any category | at least 0.65 | 0.900 | **0.225** |
| Food safety examples in the evaluation | at least 30 | 40 | 40 |
| Accuracy (information only) | not used | 0.965 | 0.750 |

The evaluation uses 200 reports whose sentence templates never appear in the training data. The first candidate reached only 0.850 food safety recall and was stopped by this gate. It missed reports that mention both lateness and warm food. The training data then received examples for a clear labelling rule (lateness plus a temperature problem is food safety), and the classifier now gives food safety errors double weight. The evaluation data and the thresholds were not changed.

## Safety at run time

| Risk | Control | Code |
|---|---|---|
| Personal details reach a model | Our own code masks details with a fixed format, and names that follow phrases such as "this is". A Bedrock guardrail then looks for other names and addresses. If the guardrail is down, no model is called. | [redaction.py](app/redaction.py), [guardrail.py](app/guardrail.py) |
| Instructions hidden in a report | Prompt attack filter. The report is passed between tags as untrusted content. | [app.yaml](infra/app.yaml), [handover.py](app/handover.py) |
| Malformed model output | Strict JSON schema, one retry, then a fixed template | [validation.py](app/validation.py) |
| Invented facts | Every number in the output must appear in the report | [validation.py](app/validation.py) |
| "The food is safe to eat", promised refunds, links | Checked twice: by our rules and by the guardrail | [validation.py](app/validation.py), [app.yaml](infra/app.yaml) |
| A warm food report is classified as something else | Safety keywords send the case to a person. Our code, not the model, adds the instruction to hold the stock. | [routing.py](app/routing.py), [handover.py](app/handover.py) |
| A service is down | Short timeouts, fixed template or manual review queue. If the queue also fails, the caller gets HTTP 503. | [triage.py](app/triage.py) |
| Anonymous callers | The endpoint and the application URL accept only requests signed with AWS IAM | [app.yaml](infra/app.yaml) |

## Repository layout

```
app/        Lambda function: privacy, classification, routing, note, validation
ml/         Training, evaluation, gate, serving container
pipeline/   SageMaker pipeline definition and runner
infra/      CloudFormation: IAM and registry, endpoint, application, optional Studio
scripts/    Setup, approval, deployment, verification, cleanup
config/     Gate thresholds and project settings (no secrets)
data/       Synthetic data and its generator
events/     Example reports with invented personal details
tests/      Tests that run without AWS
docs/       Diagram, decision note, runbook, evidence
```

## Limitations

- Synthetic reports are cleaner than real ones. The scores prove that the release process works, not how the model would perform in production.
- One person plays developer and reviewer here. In a company these must be different people.
- Automatic masking can miss an unusual name. The original report should stay in the source system with its own access control.
- There is no drift monitoring yet. Before real use, a sample of routed cases should be checked every week.
