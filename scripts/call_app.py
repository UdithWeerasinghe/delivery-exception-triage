"""Call the deployed application with an AWS signature (SigV4).

  python3 scripts/call_app.py events/02-food-safety-with-pii.json
  python3 scripts/call_app.py events/01-late-delivery.json --unsigned      (expects HTTP 403)
  python3 scripts/call_app.py events/01-late-delivery.json --simulate foundation_model_down
"""

import argparse
import json
from pathlib import Path
import urllib.error
import urllib.request

import boto3
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

ROOT = Path(__file__).resolve().parents[1]


def project():
    for line in (ROOT / "config" / "project.env").read_text(encoding="utf-8").splitlines():
        if line.startswith("PROJECT="):
            return line.split("=", 1)[1]
    raise SystemExit("PROJECT is missing in config/project.env")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("event", type=Path)
    parser.add_argument("--simulate", choices=["foundation_model_down", "classifier_down", "unsafe_output"])
    parser.add_argument("--unsigned", action="store_true", help="send no signature")
    args = parser.parse_args()

    session = boto3.Session()
    stack = session.client("cloudformation").describe_stacks(StackName=f"{project()}-app")["Stacks"][0]
    url = next(item["OutputValue"] for item in stack["Outputs"] if item["OutputKey"] == "AppUrl")

    payload = json.loads(args.event.read_text(encoding="utf-8"))
    if args.simulate:
        payload["simulate"] = args.simulate
    print("REQUEST")
    print(json.dumps(payload, indent=2, ensure_ascii=False))

    request = AWSRequest("POST", url, data=json.dumps(payload).encode("utf-8"),
                         headers={"Content-Type": "application/json"})
    if not args.unsigned:
        SigV4Auth(session.get_credentials().get_frozen_credentials(), "lambda",
                  session.region_name).add_auth(request)
    call = urllib.request.Request(url, data=request.data, headers=dict(request.headers), method="POST")
    try:
        with urllib.request.urlopen(call, timeout=200) as response:
            status, body = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, body = error.code, error.read()

    print(f"\nRESPONSE  HTTP {status}")
    try:
        print(json.dumps(json.loads(body), indent=2, ensure_ascii=False))
    except ValueError:
        print(body.decode("utf-8", "replace"))


if __name__ == "__main__":
    main()
