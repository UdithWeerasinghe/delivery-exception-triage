"""Call the SageMaker endpoint and check that its answer is usable."""

import json

CATEGORIES = {
    "billing_dispute",
    "damaged_goods",
    "food_safety",
    "late_delivery",
    "missing_or_wrong_items",
}


class InvalidPrediction(Exception):
    """The endpoint answered, but not in the agreed format."""


def validate(prediction):
    if not isinstance(prediction, dict):
        raise InvalidPrediction("prediction is not an object")
    category, score = prediction.get("category"), prediction.get("score")
    version = prediction.get("modelVersion")
    if category not in CATEGORIES:
        raise InvalidPrediction("unknown category")
    if type(score) not in (int, float) or not 0 <= score <= 1:
        raise InvalidPrediction("score is not between 0 and 1")
    if not isinstance(version, str) or not version:
        raise InvalidPrediction("model version is missing")
    return {"category": category, "score": score, "modelVersion": version}


class Classifier:
    """boto3 signs every request with the function's IAM role. Anonymous calls are refused."""

    def __init__(self, client, endpoint_name):
        self._client, self._endpoint = client, endpoint_name

    def classify(self, text, endpoint_name=None):
        response = self._client.invoke_endpoint(
            EndpointName=endpoint_name or self._endpoint,
            ContentType="application/json",
            Accept="application/json",
            Body=json.dumps({"text": text}).encode("utf-8"),
        )
        try:
            prediction = json.loads(response["Body"].read())
        except ValueError as error:
            raise InvalidPrediction("answer is not JSON") from error
        return validate(prediction)
