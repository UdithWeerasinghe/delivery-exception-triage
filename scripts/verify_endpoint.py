"""Check the live endpoint: right version, correct answers, bad input and anonymous calls refused.

Without arguments it reads the endpoint name and the expected version from the serving stack.
"""

import argparse
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

GOLDEN = Path(__file__).resolve().parents[1] / "events" / "golden-cases.json"


def invoke(client, endpoint, body, attempts=5):
    for attempt in range(1, attempts + 1):
        try:
            response = client.invoke_endpoint(
                EndpointName=endpoint, ContentType="application/json", Body=json.dumps(body))
            return json.loads(response["Body"].read())
        except (BotoCoreError, ClientError) as error:
            # A serverless endpoint may need a moment to start. Client errors are final.
            if attempt == attempts or "400" in str(error):
                raise
            print(f"  attempt {attempt} failed ({type(error).__name__}), trying again")
            time.sleep(5 * attempt)


def anonymous_status(region, endpoint):
    """Call the same address without a signature. AWS must refuse it."""
    request = urllib.request.Request(
        f"https://runtime.sagemaker.{region}.amazonaws.com/endpoints/{endpoint}/invocations",
        data=b'{"text": "test"}', headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code


def live_release():
    settings = (GOLDEN.parents[1] / "config" / "project.env").read_text(encoding="utf-8").splitlines()
    project = next(line.split("=", 1)[1] for line in settings if line.startswith("PROJECT="))
    stack = boto3.client("cloudformation").describe_stacks(StackName=f"{project}-serving")["Stacks"][0]
    outputs = {item["OutputKey"]: item["OutputValue"] for item in stack["Outputs"]}
    return outputs["EndpointName"], outputs["ReleaseVersion"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint")
    parser.add_argument("--expect-version")
    args = parser.parse_args()
    if not args.endpoint or not args.expect_version:
        args.endpoint, args.expect_version = live_release()
    client = boto3.client("sagemaker-runtime", config=Config(read_timeout=60, retries={"total_max_attempts": 1}))
    region, failures = client.meta.region_name, []

    print(f"Authenticated inference on {args.endpoint}, expected version {args.expect_version}")
    for case in json.loads(GOLDEN.read_text(encoding="utf-8")):
        answer = invoke(client, args.endpoint, {"text": case["text"]})
        good = answer["category"] == case["category"] and answer["modelVersion"] == args.expect_version
        print(f"  {'PASS' if good else 'FAIL'}  {json.dumps(answer)}")
        if not good:
            failures.append(f"expected {case['category']} from {args.expect_version}, got {answer}")

    try:
        invoke(client, args.endpoint, {"text": 42})
        failures.append("invalid input was accepted")
    except ClientError as error:
        print(f"  PASS  invalid input refused ({error.response['Error']['Code']})")

    status = anonymous_status(region, args.endpoint)
    print(f"  {'PASS' if status == 403 else 'FAIL'}  request without credentials: HTTP {status}")
    if status != 403:
        failures.append("the anonymous request was not refused")

    for failure in failures:
        print(f"FAILED: {failure}")
    raise SystemExit(1 if failures else 0)


if __name__ == "__main__":
    main()
