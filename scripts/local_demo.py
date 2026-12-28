"""Try the whole workflow on your own computer, without AWS and without cost.

The classifier is the real one, trained when this starts. The Bedrock guardrail, the
foundation model and the queue are simple stand-ins, so this output is for learning and
testing only. It is not evidence of a cloud deployment.

Run: python scripts/local_demo.py
"""

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / folder) for folder in ("app", "ml", "tests")]

from classifier import Classifier  # noqa: E402
from dataset import load  # noqa: E402
from fakes import FakeBedrock, FakeQueue, FakeSageMaker  # noqa: E402
from guardrail import Guardrail  # noqa: E402
from handover import HandoverWriter  # noqa: E402
import serve  # noqa: E402
from train import build_model  # noqa: E402
from triage import Triage  # noqa: E402


def main():
    model = build_model().fit(*load(ROOT / "data" / "train.csv"))
    bedrock, queue = FakeBedrock(), FakeQueue()
    guardrail = Guardrail(bedrock, "local", "1")
    triage = Triage(
        guardrail=guardrail,
        classifier=Classifier(FakeSageMaker(model=lambda body: serve.classify(model, "local", body)), "local"),
        writer=HandoverWriter(bedrock, "local", guardrail), queue=queue, minimum_score=0.45,
        log=lambda event, **fields: print("LOG", json.dumps({"event": event, **fields})))

    cases = [("01-late-delivery", None), ("02-food-safety-with-pii", None), ("03-late-and-warm", None),
             ("04-prompt-attack", None), ("01-late-delivery", "foundation_model_down"),
             ("01-late-delivery", "unsafe_output"), ("01-late-delivery", "classifier_down")]
    for name, simulate in cases:
        event = json.loads((ROOT / "events" / f"{name}.json").read_text(encoding="utf-8"))
        print(f"\n=== {name}{f' + {simulate}' if simulate else ''}")
        print("IN ", event["message"])
        print("OUT", json.dumps(triage.run(event["caseId"], event["message"], simulate), indent=2))
    print(f"\nCases waiting for a person: {[message['caseId'] for message in queue.messages]}")


if __name__ == "__main__":
    main()
