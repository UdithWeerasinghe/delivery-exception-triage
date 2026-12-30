# Runbook

From an empty AWS account to a verified deployment, and back to an empty account. You need a browser and Git. Docker and the AWS tools are not needed on your computer: images are built by GitHub Actions and commands run in **AWS CloudShell**.

Plan about two hours. Most of it is waiting for AWS.

## 1. Prepare the AWS account

1. Sign in to the [AWS console](https://console.aws.amazon.com/) with administrator rights. This depends on the account type:
   - **New AWS experience** (sign-in with an AWS Builder ID, used for this project): the normal login already has administrator access and there is no root user. IAM users cannot sign in to the console, so do not create one.
   - **Traditional account:** use an IAM user with `AdministratorAccess`, not the root user.
2. Use one Region for everything. This project runs in **Asia Pacific (Mumbai) `ap-south-1`**. In the new AWS experience the Region is assigned and cannot be changed. You can read it at [settings.aws.com](https://settings.aws.com) under **Project > Overview > Additional Info**. If yours is different, replace `ap-south-1` in the steps below.
3. Open **Billing and Cost Management > Budgets > Create budget**, use the *Monthly cost budget* template and set 5 USD with your email address.

**Cost.** Nothing here runs all the time. Training and evaluation are billed for a few minutes per run, the serverless endpoint and Lambda only while they answer, and Bedrock per request. The expected total is below 2 USD. This is an estimate, so check **Billing > Bills** the next day. Prices: [SageMaker AI](https://aws.amazon.com/sagemaker/ai/pricing/), [Bedrock](https://aws.amazon.com/bedrock/pricing/).

## 2. Put the code on GitHub

Create an **empty public repository** named `delivery-exception-triage` on GitHub (no README, no licence). Then run this in the project folder:

```bash
git init -b main
git add .
git status          # check the list: no passwords, keys or .env files
git commit -m "Delivery exception triage prototype"
git remote add origin https://github.com/YOUR_USER/delivery-exception-triage.git
git push -u origin main
```

Open the **Actions** tab. Workflow **1 - Tests** must be green. Workflow **2** shows *skipped*, which is correct because AWS is not connected yet.

## 3. Connect AWS and GitHub

Open **CloudShell** (the terminal icon in the top bar of the AWS console) and run:

```bash
echo 'export AWS_REGION=ap-south-1 AWS_DEFAULT_REGION=ap-south-1' >> ~/.bashrc
source ~/.bashrc
git clone https://github.com/YOUR_USER/delivery-exception-triage.git
cd delivery-exception-triage
bash scripts/preflight.sh
```

Every line should say `OK`. If a line says `FAIL`, use the troubleshooting table below before you continue.

```bash
bash scripts/bootstrap.sh YOUR_USER/delivery-exception-triage
```

This creates the bucket, the image repository, the model registry and all IAM roles (about 3 minutes). At the end it prints three values. In GitHub open **Settings > Secrets and variables > Actions > Variables tab > New repository variable** and add them:

| Name | Value |
|---|---|
| `AWS_REGION` | `ap-south-1` |
| `AWS_BUILD_ROLE_ARN` | printed by the script |
| `AWS_DEPLOY_ROLE_ARN` | printed by the script |

## 4. Build the first model candidate

GitHub: **Actions > 2 - Build model candidate > Run workflow**, keep `train.csv`. It takes 10 to 20 minutes.

The run summary shows the metrics table and the ARN of the new package with the status `PendingManualApproval`. Copy the ARN.

Optional, for a screenshot of the pipeline graph: run `bash scripts/deploy-studio.sh` in CloudShell and follow the printed path. In Studio open **Pipelines > delivery-triage-pipeline > Executions**.

## 5. Prove that the gate rejects a bad model

1. Local test (the assignment asks for this one): `python ml/local_release_test.py --data data/train_degraded.csv`
2. Cloud drill (extra evidence): run workflow **2** again and choose `train_degraded.csv`. The SageMaker execution ends as *Failed* at `RejectBelowGate`, no package is created, and the workflow is green because the rejection was expected.

## 6. Prove that an unapproved model cannot be deployed

GitHub: **Actions > 3 - Deploy approved model > Run workflow** and paste the ARN from step 4. The run must stop with `BLOCKED: only Approved and Completed packages can be deployed.` Keep a screenshot.

## 7. Review, approve and deploy

In CloudShell:

```bash
bash scripts/list-releases.sh
bash scripts/approve-model.sh 1 "Food safety recall and macro F1 are above the release criteria"
```

`1` is the version number in the first column. Then run workflow **3** again with the same ARN (about 5 to 10 minutes). It deploys the endpoint, checks five golden cases, the live version, invalid input and a request without credentials.

## 8. Deploy the application

GitHub: **Actions > 4 - Deploy application > Run workflow** and tick **demo_simulations**. It creates the guardrail, the Lambda function, the authenticated URL and the review queue.

## 9. Test everything

In CloudShell, run `git pull` first if you pushed changes.

| Command | Expected result |
|---|---|
| `python3 scripts/verify_endpoint.py` | every line says `PASS` |
| `python3 scripts/call_app.py events/01-late-delivery.json` | routed to Transport Control, note from the foundation model |
| `python3 scripts/call_app.py events/02-food-safety-with-pii.json` | four detail types masked, urgency high, hold instruction first |
| `python3 scripts/call_app.py events/03-late-and-warm.json` | `needs_review`, reason `possible_food_safety_risk` |
| `python3 scripts/call_app.py events/04-prompt-attack.json` | `input_blocked`, no model called |
| `python3 scripts/call_app.py events/05-invalid.json` | HTTP 400 |
| `python3 scripts/call_app.py events/01-late-delivery.json --unsigned` | HTTP 403 |
| `python3 scripts/call_app.py events/01-late-delivery.json --simulate unsafe_output` | unsafe text stopped, template note |
| `python3 scripts/call_app.py events/01-late-delivery.json --simulate foundation_model_down` | template note, the case is still routed |
| `python3 scripts/call_app.py events/01-late-delivery.json --simulate classifier_down` | `needs_review`, reason `classifier_unavailable` |

The first call after a pause can take 10 to 30 seconds because the endpoint starts from zero. The two *down* simulations call a model or endpoint that does not exist, so the error comes from the real AWS service.

Show that the review queue holds redacted text only:

```bash
source scripts/common.sh
aws sqs receive-message --queue-url "$(stack_output app ReviewQueueUrl)" \
  --max-number-of-messages 5 --query 'Messages[].Body'
```

Show the logs, which contain no report text:

```bash
aws logs tail /aws/lambda/delivery-triage-app --since 1h --format short | grep '"event"'
```

## 10. Create a second version

Run workflow **2** again with `train.csv`, approve version 2 and deploy it with workflow **3**. The registry now has a real history, and the deployment summary shows version 1 as **Rollback target**. See [ROLLBACK.md](ROLLBACK.md).

## 11. Save the evidence and clean up

1. Collect everything listed in [evidence/README.md](evidence/README.md) and push it.
2. Record the demonstration.
3. When both are safe, delete all resources in CloudShell:

   ```bash
   bash scripts/cleanup.sh          # shows what will be deleted
   bash scripts/cleanup.sh --yes    # deletes it, cannot be undone
   ```

   If a registry version is still being deleted, wait a minute and run the last command again.

## Troubleshooting

| Problem | What to do |
|---|---|
| Preflight: `training job usage: 0` | New accounts can have no training job quota at all. Keep `TRAINING_JOB_TYPE=processing` in `config/project.env`: the pipeline then trains in a processing job with the same image and script. With quota, set it to `training` and choose `TRAINING_INSTANCE_TYPE` and `TRAINING_USE_SPOT`. |
| Preflight: `processing job usage: 0` | Set `PROCESSING_INSTANCE_TYPE=ml.t3.large`, or request an increase. |
| Preflight: serverless quota is too low | Set `SERVING_MODE=realtime`. This endpoint is billed while it exists, so clean up the same day. |
| Preflight: Bedrock `HTTP_403`, `HTTP_404` or `HTTP_429` | Check the Region and the model name in `config/project.env`. New accounts can have a daily limit of zero on the `bedrock-runtime` endpoint (*Too many tokens per day*). This project uses the `bedrock-mantle` endpoint, which has separate limits. |
| Workflow: `Not authorized to perform sts:AssumeRoleWithWebIdentity` | The repository was renamed or recreated after the setup. Run `bootstrap.sh` again with the current name. Check that you started the workflow on `main`. |
| `bootstrap.sh` cannot read the repository | A private repository is not visible without a login. Open `https://api.github.com/repos/YOUR_USER/delivery-exception-triage` while the repository is public, or set the ids first: `export GITHUB_OWNER_ID=... GITHUB_REPO_ID=...` |
| A stack is in `ROLLBACK_COMPLETE` | The first creation failed. Read the reason in **CloudFormation > Events**, delete that stack and run the step again. |
| Pipeline step failed | `aws logs tail /aws/sagemaker/TrainingJobs --since 1h`, or `ProcessingJobs` for the evaluation and for training in a processing job. |
| `ModelError` or timeout on the first request | The serverless endpoint was starting. Try again after 30 seconds. |
| The note always comes from the template | Look at `fallbackReason` and `fallbackDetail` in the response. They name the exact check or AWS error. |
| A GitHub workflow is denied by AWS | The same script works in CloudShell with your administrator user, for example `bash scripts/deploy-app.sh`. Use this to find the missing permission, add it to `infra/bootstrap.yaml` and run `bootstrap.sh` again. |
