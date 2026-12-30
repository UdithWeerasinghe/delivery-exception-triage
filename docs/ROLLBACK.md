# Rollback

A rollback deploys an earlier **approved** registry version again. Nothing is rebuilt or retrained: the package still points to the original model file and to the original container image, pinned by its digest.

## When

- The verification step of a deployment fails.
- Food safety cases are missed, or the share of manual reviews rises sharply after a release.
- The endpoint returns errors or becomes slow after a release.

## How

1. List the versions and find the last good one with the status `Approved`:

   ```bash
   bash scripts/list-releases.sh
   ```

   The summary of the last deployment run also shows the previous package as **Rollback target**.
2. In GitHub open **Actions > 3 - Deploy approved model > Run workflow**, paste the ARN of that version and run it.
3. Reject the faulty version, so nobody can deploy it again by mistake:

   ```bash
   bash scripts/approve-model.sh VERSION_NUMBER "Rolled back: missed food safety cases" Rejected
   ```

SageMaker prepares the new endpoint configuration first and keeps the current version answering until it is ready. If the update fails, CloudFormation returns to the configuration that was active before.

## How to verify

The deployment workflow does these checks itself. To repeat them by hand:

```bash
python3 scripts/verify_endpoint.py
```

| Check | Expected result |
|---|---|
| `modelVersion` in five live answers | the release name of the earlier version |
| Categories of the five golden cases | all correct |
| Invalid input | refused |
| Request without credentials | HTTP 403 |
| `bash scripts/list-releases.sh` | `<- live` is next to the earlier version |

Finally, send one food safety report through the application (`events/02-food-safety-with-pii.json`) and compare `classification.modelVersion`.

## Rollback drill

On 31 December 2026 the live endpoint was rolled back from version 2 (`v5.1-33a01db`) to version 1 (`v3.1-c01ea75`) with this procedure: [run 52864732212](https://github.com/UdithWeerasinghe/delivery-exception-triage/actions/runs/52864732212). Version 2 was not faulty, so step 3 was skipped. The endpoint update took about seven minutes. All five live answers then came from `v3.1-c01ea75` with the correct categories, the invalid input was refused and the request without credentials got HTTP 403.

## Limits

A rollback restores the model and its container. It does not change the guardrail, the prompt or the application code. For those, revert the commit and run workflow 4.
