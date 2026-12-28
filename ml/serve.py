"""Serve the classifier using SageMaker's container contract: GET /ping, POST /invocations.

Adapted from src/serve.py in the SageMaker workshop repository (see docs/ATTRIBUTION.md).
"""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path

import joblib

MODEL_FILE = "delivery_exception_classifier.joblib"
VERSION_FILE = "model-version.txt"
MAX_REQUEST_BYTES = 16_384
MAX_TEXT_CHARS = 4_000


def classify(model, version, payload):
    text = payload.get("text") if isinstance(payload, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be a non-empty string")
    if len(text) > MAX_TEXT_CHARS:
        raise ValueError(f"text must be at most {MAX_TEXT_CHARS} characters")
    probabilities = model.predict_proba([text])[0]
    best = int(probabilities.argmax())
    return {
        "category": str(model.classes_[best]),
        "score": round(float(probabilities[best]), 4),
        "modelVersion": version,
    }


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, body):
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/ping":
            self.respond(200, {"status": "ok"})
        else:
            self.respond(404, {"error": "unknown route"})

    def do_POST(self):
        if self.path != "/invocations":
            return self.respond(404, {"error": "unknown route"})
        if self.headers.get_content_type() != "application/json":
            return self.respond(415, {"error": "Content-Type must be application/json"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if not 0 < size <= MAX_REQUEST_BYTES:
            return self.respond(400, {"error": "invalid body length"})
        self.connection.settimeout(5)
        try:
            result = classify(self.server.model, self.server.version, json.loads(self.rfile.read(size)))
        except TimeoutError:
            return self.respond(408, {"error": "request body timed out"})
        except json.JSONDecodeError:
            return self.respond(400, {"error": "body must be valid JSON"})
        except (ValueError, RecursionError) as error:
            return self.respond(400, {"error": str(error)})
        return self.respond(200, result)

    def log_message(self, *_):
        """Never log request content."""


def load_model(folder):
    folder = Path(folder)
    # The archive comes from our own access-controlled bucket, so loading it is acceptable.
    model = joblib.load(folder / MODEL_FILE)
    version = (folder / VERSION_FILE).read_text(encoding="utf-8").strip()
    if not version:
        raise ValueError(f"{VERSION_FILE} must contain a version")
    return model, version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["serve"])
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--model-dir", default=os.environ.get("MODEL_DIR", "/opt/ml/model"))
    args = parser.parse_args()

    model, version = load_model(args.model_dir)
    model.predict_proba(["startup check"])
    with ThreadingHTTPServer((args.bind, args.port), Handler) as server:
        server.model, server.version = model, version
        print(json.dumps({"event": "ready", "modelVersion": version}), flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
