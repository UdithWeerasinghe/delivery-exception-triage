"""Train the real model once, then test the gate and the HTTP contract."""

import json
from pathlib import Path
import sys
import threading
import urllib.error
import urllib.request

import pytest

import evaluate
import gate
import local_release_test
import serve
import train

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def good(tmp_path_factory):
    folder = tmp_path_factory.mktemp("good")
    report = local_release_test.run(ROOT / "data" / "train.csv", "v-good", folder)
    return folder, report


def test_good_model_passes_the_gate(good):
    metrics = good[1]["multiclass_classification_metrics"]
    assert gate.check(metrics, gate.thresholds()) == []


def test_bad_model_fails_the_gate_because_it_misses_food_safety(tmp_path):
    report = local_release_test.run(ROOT / "data" / "train_degraded.csv", "v-bad", tmp_path)
    failures = gate.check(report["multiclass_classification_metrics"], gate.thresholds())
    assert any(failure.startswith("food_safety_recall") for failure in failures)


def test_package_from_a_processing_job_can_be_evaluated(tmp_path, monkeypatch):
    package, report = tmp_path / "package" / "model.tar.gz", tmp_path / "evaluation.json"
    monkeypatch.setattr(sys, "argv", [
        "train.py", "--data", str(ROOT / "data" / "train.csv"), "--model-dir", str(tmp_path / "model"),
        "--package", str(package), "--version", "v-package"])
    train.main()
    monkeypatch.setattr(sys, "argv", [
        "evaluate.py", "--model", str(package), "--data", str(ROOT / "data" / "eval.csv"), "--report", str(report)])
    evaluate.main()
    assert json.loads(report.read_text(encoding="utf-8"))["modelVersion"] == "v-package"


def test_evaluation_reports_are_not_in_the_training_data():
    def texts(name):
        return set((ROOT / "data" / name).read_text(encoding="utf-8").splitlines()[1:])
    assert not texts("train.csv") & texts("eval.csv")


@pytest.fixture(scope="module")
def server(good):
    httpd = serve.ThreadingHTTPServer(("127.0.0.1", 0), serve.Handler)
    httpd.model, httpd.version = serve.load_model(good[0])
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


def post(url, body, content_type="application/json"):
    request = urllib.request.Request(f"{url}/invocations", data=body, headers={"Content-Type": content_type})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read())
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read())


def test_golden_cases_and_version(server):
    for case in json.loads((ROOT / "events" / "golden-cases.json").read_text(encoding="utf-8")):
        status, answer = post(server, json.dumps({"text": case["text"]}).encode())
        assert status == 200 and answer["category"] == case["category"], (case, answer)
        assert answer["modelVersion"] == "v-good"


@pytest.mark.parametrize("body", [b"{", b"[]", b"{}", b'{"text": 42}', b'{"text": " "}'])
def test_bad_input_is_refused(server, body):
    assert post(server, body)[0] == 400


def test_wrong_content_type_is_refused(server):
    assert post(server, b"text", "text/plain")[0] == 415
