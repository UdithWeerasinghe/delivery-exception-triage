import json

import handler

EVENT = {"caseId": "CASE-1001", "message": "The truck has not arrived yet, please check."}


class Context:
    aws_request_id = "request-1"


class BrokenService:
    def run(self, *_):
        raise RuntimeError("secret internal detail")


def call(body, monkeypatch, simulations="false"):
    monkeypatch.setenv("DEMO_SIMULATIONS", simulations)
    response = handler.lambda_handler({"body": body if isinstance(body, str) else json.dumps(body)}, Context())
    return response["statusCode"], json.loads(response["body"])


def test_bad_requests_are_refused(monkeypatch):
    for body in ("{", "[]", {}, {**EVENT, "caseId": "1; DROP"}, {**EVENT, "message": ""},
                 {**EVENT, "message": "x" * 2001}, {**EVENT, "simulate": "anything"}):
        assert call(body, monkeypatch)[0] == 400


def test_simulations_are_off_unless_enabled(monkeypatch):
    assert call({**EVENT, "simulate": "unsafe_output"}, monkeypatch)[0] == 400


def test_unexpected_errors_reveal_nothing(monkeypatch, capsys):
    monkeypatch.setattr(handler, "_service", BrokenService())
    status, body = call(EVENT, monkeypatch)
    assert status == 500 and "secret" not in json.dumps(body)
    output = capsys.readouterr().out
    assert "secret" not in output and EVENT["message"] not in output
