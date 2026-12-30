"""Call the managed foundation model on Amazon Bedrock.

Uses the Chat Completions API of the bedrock-mantle endpoint. boto3 has no client for this
endpoint, so we sign the request with the function's IAM role ourselves. No API key exists.
The endpoint has no built-in guardrail. handover.py sends every answer through ours.
"""

import json
import urllib.error
import urllib.request

from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest

ATTEMPTS = 2


class FoundationModelError(Exception):
    """The model could not be reached or refused the request. Holds only a short code."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class FoundationModel:
    def __init__(self, credentials, region, model_id, timeout=20):
        self._credentials, self._region = credentials, region
        self._model_id, self._timeout = model_id, timeout

    def complete(self, system, user, model_id=None):
        """Return the answer text. Raise FoundationModelError if there is none."""
        body = json.dumps({
            "model": model_id or self._model_id,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            # The limit includes the short reasoning that this model does before it answers.
            "max_tokens": 1500,
            "reasoning_effort": "low",
            "temperature": 0,
        }).encode("utf-8")
        for attempt in range(1, ATTEMPTS + 1):
            try:
                answer = self._post(body)
                return answer["choices"][0]["message"].get("content") or ""
            except urllib.error.HTTPError as error:
                code, temporary = f"HTTP_{error.code}", error.code == 429 or error.code >= 500
            except OSError as error:  # Includes timeouts and connection errors.
                code, temporary = type(error).__name__, True
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                code, temporary = "unexpected_format", False
            if not temporary or attempt == ATTEMPTS:
                raise FoundationModelError(code)

    def _post(self, body):
        url = f"https://bedrock-mantle.{self._region}.api.aws/v1/chat/completions"
        request = AWSRequest("POST", url, data=body, headers={"Content-Type": "application/json"})
        SigV4Auth(self._credentials.get_frozen_credentials(), "bedrock-mantle", self._region).add_auth(request)
        call = urllib.request.Request(url, data=body, headers=dict(request.headers), method="POST")
        with urllib.request.urlopen(call, timeout=self._timeout) as response:
            return json.loads(response.read())
