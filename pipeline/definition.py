"""Build the SageMaker Pipelines definition: train, evaluate, gate, register.

Extended from scripts/pipeline-definition.py in the workshop repository
(see docs/ATTRIBUTION.md). Main changes: several gate criteria read from
config/gate.json, managed spot training, separate evaluation data and a training data
parameter that lets us prove the gate in the cloud with a bad dataset.
"""

EVALUATION_REPORT = "EvaluationReport"
METRICS_PATH = "multiclass_classification_metrics"


def _processing_input(name, uri):
    return {
        "InputName": name,
        "S3Input": {
            "S3Uri": uri,
            "LocalPath": f"/opt/ml/processing/{name}",
            "S3DataType": "S3Prefix",
            "S3InputMode": "File",
            "S3DataDistributionType": "FullyReplicated",
        },
    }


def _condition(metric, limit):
    return {
        "Type": "GreaterThanOrEqualTo",
        "LeftValue": {"Std:JsonGet": {
            "PropertyFile": {"Get": f"Steps.EvaluateModel.PropertyFiles.{EVALUATION_REPORT}"},
            "Path": f"{METRICS_PATH}.{metric}.value",
        }},
        # A literal, not a parameter: a threshold can only change through a reviewed commit.
        "RightValue": limit,
    }


def _training_as_processing(bucket, image, role, version, instance):
    """Train in a processing job, for accounts without any training job quota.

    Same image and same train.py. The script packs the model, because only a real
    training job does that automatically. Returns the step and the model location.
    """
    folder = [f"s3://{bucket}/training-output", {"Get": "Execution.PipelineExecutionId"}]
    step = {
        "Name": "TrainModel",
        "Type": "Processing",
        "Arguments": {
            "RoleArn": role,
            "AppSpecification": {
                "ImageUri": image,
                "ContainerEntrypoint": ["python", "/opt/program/train.py"],
                "ContainerArguments": [
                    "--data", "/opt/ml/processing/train",
                    "--model-dir", "/tmp/model",
                    "--package", "/opt/ml/processing/package/model.tar.gz",
                ],
            },
            "Environment": {"MODEL_VERSION": version},
            "ProcessingInputs": [_processing_input("train", {"Get": "Parameters.TrainingDataUri"})],
            "ProcessingResources": {"ClusterConfig": {
                "InstanceCount": 1, "InstanceType": instance, "VolumeSizeInGB": 10,
            }},
            "ProcessingOutputConfig": {"Outputs": [{
                "OutputName": "package",
                "S3Output": {
                    "S3Uri": {"Std:Join": {"On": "/", "Values": folder}},
                    "LocalPath": "/opt/ml/processing/package",
                    "S3UploadMode": "EndOfJob",
                },
            }]},
            "NetworkConfig": {"EnableNetworkIsolation": True},
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
        },
    }
    return step, {"Std:Join": {"On": "/", "Values": [*folder, "model.tar.gz"]}}


def build(*, bucket, train_uri, eval_uri, training_image, serving_image, job_role, package_group,
          version, commit, criteria, limits, training_instance, use_spot, processing_instance,
          train_as_processing=False):
    model_uri = {"Get": "Steps.TrainModel.ModelArtifacts.S3ModelArtifacts"}
    report_folder = [f"s3://{bucket}/evaluation-output", {"Get": "Execution.PipelineExecutionId"}]

    stopping = {"MaxRuntimeInSeconds": 900}
    if use_spot:
        stopping["MaxWaitTimeInSeconds"] = 3600

    train = {
        "Name": "TrainModel",
        "Type": "Training",
        "Arguments": {
            "RoleArn": job_role,
            "AlgorithmSpecification": {"TrainingImage": training_image, "TrainingInputMode": "File"},
            "InputDataConfig": [{
                "ChannelName": "train",
                "DataSource": {"S3DataSource": {
                    "S3DataType": "S3Prefix",
                    "S3Uri": {"Get": "Parameters.TrainingDataUri"},
                    "S3DataDistributionType": "FullyReplicated",
                }},
            }],
            "OutputDataConfig": {"S3OutputPath": f"s3://{bucket}/training-output"},
            "ResourceConfig": {
                "InstanceType": training_instance, "InstanceCount": 1, "VolumeSizeInGB": 10,
            },
            "StoppingCondition": stopping,
            "EnableManagedSpotTraining": use_spot,
            "Environment": {"MODEL_VERSION": version},
            "EnableNetworkIsolation": True,
        },
    }

    if train_as_processing:
        train, model_uri = _training_as_processing(
            bucket, training_image, job_role, version, processing_instance)

    evaluate = {
        "Name": "EvaluateModel",
        "Type": "Processing",
        "DependsOn": ["TrainModel"],
        "PropertyFiles": [{
            "PropertyFileName": EVALUATION_REPORT,
            "OutputName": "evaluation",
            "FilePath": "evaluation.json",
        }],
        "Arguments": {
            "RoleArn": job_role,
            "AppSpecification": {
                "ImageUri": training_image,
                "ContainerEntrypoint": ["python", "/opt/program/evaluate.py"],
                "ContainerArguments": [
                    "--model", "/opt/ml/processing/model/model.tar.gz",
                    "--data", "/opt/ml/processing/data/eval.csv",
                    "--report", "/opt/ml/processing/evaluation/evaluation.json",
                ],
            },
            "ProcessingInputs": [
                _processing_input("model", model_uri), _processing_input("data", eval_uri),
            ],
            "ProcessingResources": {"ClusterConfig": {
                "InstanceCount": 1, "InstanceType": processing_instance, "VolumeSizeInGB": 10,
            }},
            "ProcessingOutputConfig": {"Outputs": [{
                "OutputName": "evaluation",
                "S3Output": {
                    "S3Uri": {"Std:Join": {"On": "/", "Values": report_folder}},
                    "LocalPath": "/opt/ml/processing/evaluation",
                    "S3UploadMode": "EndOfJob",
                },
            }]},
            "NetworkConfig": {"EnableNetworkIsolation": True},
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
        },
    }

    register = {
        "Name": "RegisterCandidate",
        "Type": "RegisterModel",
        "Arguments": {
            "ModelPackageGroupName": package_group,
            "ModelPackageDescription": f"Delivery exception classifier {version}",
            "ModelApprovalStatus": "PendingManualApproval",
            "SkipModelValidation": "All",
            "CustomerMetadataProperties": {"ReleaseVersion": version, "GitCommit": commit},
            "InferenceSpecification": {
                "Containers": [{"Image": serving_image, "ModelDataUrl": model_uri}],
                "SupportedContentTypes": ["application/json"],
                "SupportedResponseMIMETypes": ["application/json"],
                "SupportedRealtimeInferenceInstanceTypes": ["ml.t2.medium", "ml.m5.large"],
            },
            "ModelMetrics": {"ModelQuality": {"Statistics": {
                "ContentType": "application/json",
                "S3Uri": {"Std:Join": {"On": "/", "Values": [*report_folder, "evaluation.json"]}},
            }}},
        },
    }

    gate = {
        "Name": "CheckQualityGate",
        "Type": "Condition",
        "Arguments": {
            # Every condition must be true.
            "Conditions": [_condition(metric, limits[name]) for metric, name in criteria.items()],
            "IfSteps": [register],
            "ElseSteps": [{
                "Name": "RejectBelowGate",
                "Type": "Fail",
                "Arguments": {
                    "ErrorMessage": "Model is below the quality gate in config/gate.json. Not registered.",
                },
            }],
        },
    }

    return {
        "Version": "2020-12-01",
        "Metadata": {},
        "Parameters": [{
            "Name": "TrainingDataUri", "Type": "String", "DefaultValue": train_uri,
        }],
        "Steps": [train, evaluate, gate],
    }
