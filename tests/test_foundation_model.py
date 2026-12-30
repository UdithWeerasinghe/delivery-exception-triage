"""Check the signed request to the model endpoint and every way it can fail. No network is used."""

import io
import json
import urllib.error

from botocore.credentials import Credentials
import pytest

import foundation_model
from foundation_model import FoundationModel, FoundationModelError

ANSWER = {"choices": [{"message": {"role": "assistant", "content": "ready"}}]}


def run(monkeypatch, *results, **arguments):
    """Give each call the next result. Return the answer (or error) and the recorded calls."""
    calls, results = [], list(results)

    def urlopen(call, timeout):
        calls.append(call)
        result = results.pop(0)
        if isinstance(result, Exception):
            raise result
        return io.BytesIO(json.dumps(result).encode())

    monkeypatch.setattr(foundation_model.urllib.request, "urlopen", urlopen)
    model = FoundationModel(Credentials("AKIDEXAMPLE", "secret", "token"), "ap-south-1", "openai.gpt-oss-20b")
    try:
        return model.complete("system text", "user text", **arguments), calls
    except FoundationModelError as error:
        return error.code, calls


def http_error(status):
    return urllib.error.HTTPError("https://bedrock", status, "error", {}, io.BytesIO(b"private detail"))


def test_request_is_signed_with_iam_and_names_the_model(monkeypatch):
    answer, (call,) = run(monkeypatch, ANSWER)
    assert answer == "ready"
    assert call.full_url == "https://bedrock-mantle.ap-south-1.api.aws/v1/chat/completions"
    assert "/ap-south-1/bedrock-mantle/aws4_request" in call.get_header("Authorization")
    assert call.get_header("X-amz-security-token") == "token"
    body = json.loads(call.data)
    assert body["model"] == "openai.gpt-oss-20b"
    assert [message["content"] for message in body["messages"]] == ["system text", "user text"]


@pytest.mark.parametrize("problem", [http_error(429), http_error(503), TimeoutError(), urllib.error.URLError("down")])
def test_a_temporary_problem_is_retried_once(monkeypatch, problem):
    answer, calls = run(monkeypatch, problem, ANSWER)
    assert answer == "ready" and len(calls) == 2


@pytest.mark.parametrize("results, code", [
    ([http_error(403)], "HTTP_403"),
    ([http_error(503), http_error(503)], "HTTP_503"),
    ([TimeoutError(), TimeoutError()], "TimeoutError"),
    ([{"choices": []}], "unexpected_format"),
    ([[]], "unexpected_format"),
])
def test_a_lasting_problem_becomes_a_short_code(monkeypatch, results, code):
    answer, calls = run(monkeypatch, *results)
    assert answer == code and len(calls) == len(results)


def test_an_answer_without_text_is_empty(monkeypatch):
    assert run(monkeypatch, {"choices": [{"message": {"content": None}}]})[0] == ""
