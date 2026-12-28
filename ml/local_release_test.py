"""Run train, package, evaluate and gate locally, exactly like the cloud pipeline.

Exit code 0: the model passed and would be registered.
Exit code 1: the model failed and would NOT be registered.

  python ml/local_release_test.py --data data/train.csv            (passes)
  python ml/local_release_test.py --data data/train_degraded.csv   (fails)
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

import gate
from train import MODEL_FILE, VERSION_FILE

ROOT = Path(__file__).resolve().parents[1]


def run(data, version, workdir):
    workdir = Path(workdir)
    script = Path(__file__).resolve().parent
    subprocess.run([sys.executable, script / "train.py", "--data", data,
                    "--model-dir", workdir, "--version", version], check=True)
    archive = workdir / "model.tar.gz"
    with tarfile.open(archive, "w:gz") as handle:
        for name in (MODEL_FILE, VERSION_FILE):
            handle.add(workdir / name, arcname=name)
    report = workdir / "evaluation.json"
    subprocess.run([sys.executable, script / "evaluate.py", "--model", archive,
                    "--data", ROOT / "data" / "eval.csv", "--report", report],
                   check=True, stdout=subprocess.DEVNULL)
    return json.loads(report.read_text(encoding="utf-8"))


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "train.csv")
    parser.add_argument("--version", default="local-test")
    args = parser.parse_args()

    limits = gate.thresholds()
    with tempfile.TemporaryDirectory(prefix="release-test-") as workdir:
        report = run(args.data, args.version, workdir)

    metrics = report["multiclass_classification_metrics"]
    print(f"\nEvaluation of {report['modelVersion']} on {report['evaluationRows']} unseen reports")
    for metric, limit_name in gate.CRITERIA.items():
        value, limit = metrics[metric]["value"], limits[limit_name]
        verdict = "PASS" if value >= limit else "FAIL"
        print(f"  {verdict}  {metric:<22} {value:>7.3f}   required >= {limit}")
    print(f"  info  {'accuracy':<22} {metrics['accuracy']['value']:>7.3f}   not used by the gate")

    failures = gate.check(metrics, limits)
    if failures:
        print("\nGATE FAILED. The model is not registered and cannot be approved or deployed.")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("\nGATE PASSED. The pipeline would register this model as PendingManualApproval.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
