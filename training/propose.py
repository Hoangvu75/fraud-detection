import os
import re
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import mlflow

import files
from split import split_for

REPOSITORY = "git@github.com:Hoangvu75/fraud-detection-gitops.git"
VALUES = "platform/decision/values.yaml"
VERSIONS = "http://mlflow.localhost/#/models/fraud/versions/"
SSH = (
    "ssh -i /key/id_ed25519 -o UserKnownHostsFile=/key/known_hosts "
    "-o StrictHostKeyChecking=yes -o IdentityAgent=none -o IdentitiesOnly=yes -o BatchMode=yes"
)


def update(text: str, version: str, address: str, ask: float, block: float) -> str:
    blocks = list(
        re.finditer(r"^model:[^\n]*\n(?:[ \t#].*\n?|\r?\n)*", text, re.MULTILINE)
    )
    if len(blocks) != 1:
        raise ValueError("Expected exactly one model block.")
    match = blocks[0]
    model = match.group()
    for key, value in {
        "version": version,
        "file": address,
        "askAbove": ask,
        "blockAbove": block,
    }.items():
        pattern = rf"^(  {key}:[ \t]+)[^#\s]+(?=[ \t]*(?:#|\r?$))"
        model, count = re.subn(pattern, rf"\g<1>{value}", model, flags=re.MULTILINE)
        if count != 1:
            raise ValueError(f"Expected exactly one {key} line in model.")
    pattern = rf"^(  version:.*#.*{re.escape(VERSIONS)})\d+"
    model, count = re.subn(pattern, rf"\g<1>{version}", model, flags=re.MULTILINE)
    if count != 1:
        raise ValueError("Expected the MLflow address on the version line.")
    return text[: match.start()] + model + text[match.end() :]


def message(night: date, version: str, result: dict[str, Any]) -> str:
    split = split_for(night)
    new, running = result["new"], result["running"]
    return f"""Model fraud {version}, learned in the night of {night}

| On the same exam | Running ({running["version"]}) | New ({version}) |
| --- | ---: | ---: |
| Loss (million VND) | {running["loss_million"]:.3f} | {new["loss_million"]:.3f} |
| Stolen money lost (million VND) | {running["stolen_million"]:.3f} | {new["stolen_million"]:.3f} |
| Honest customers blocked | {running["honest_blocked"]} | {new["honest_blocked"]} |
| Honest customers asked | {running["honest_asked"]} | {new["honest_asked"]} |

The new model's loss is {result["better_percent"]:.2f}% lower.
Both models took the same exam from {split.exam_from} through {split.exam_to - timedelta(days=1)}.

{VERSIONS}{version}"""


def propose(night: date) -> None:
    result = files.read_json(night, "result.json")
    if result["worth"] is not True:
        raise ValueError("The new model did not save enough to propose it.")
    run_id = result["run_id"]
    new = result["new"]
    ask, block = new["ask_above"], new["block_above"]
    versions = mlflow.search_model_versions(
        filter_string=f"name = 'fraud' AND run_id = '{run_id}'"
    )
    if versions:
        version = versions[0].version
    else:
        tags = {"night": str(night), "ask_above": str(ask), "block_above": str(block)}
        version = mlflow.register_model(
            f"runs:/{run_id}/model", "fraud", tags=tags
        ).version
    address = (
        f"s3://fraud-mlflow/{result['experiment_id']}/{run_id}/artifacts/model.tar.gz"
    )
    with TemporaryDirectory() as folder:

        def git(*args: str) -> None:
            subprocess.run(
                ["git", *args],
                cwd=folder,
                check=True,
                env={**os.environ, "GIT_SSH_COMMAND": SSH},
            )

        git("clone", "--depth", "1", REPOSITORY, ".")
        path = Path(folder, VALUES)
        text = update(path.read_bytes().decode(), version, address, ask, block)
        path.write_bytes(text.encode())
        git(
            "-c",
            "user.name=nightly training",
            "-c",
            "user.email=nightly@fraud-detection.invalid",
            "commit",
            "-m",
            message(night, version, result),
            "--",
            VALUES,
        )
        git("push", "--force", "origin", "HEAD:refs/heads/model/next")


if __name__ == "__main__":
    propose(date.fromisoformat(sys.argv[1]))
