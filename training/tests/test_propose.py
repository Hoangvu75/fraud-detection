import subprocess
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, call

import pytest

import files
import propose

VALUES = """# Another model is one pull request that changes this block. The two limits were
# chosen for this version only, so change them together with it.
model:
  version: 1 # http://mlflow.localhost/#/models/fraud/versions/1
  file: s3://fraud-mlflow/1/3695f5f1cc2a4dd3af633fc6cd4d34e0/artifacts/model.tar.gz
  askAbove: 0.0198
  blockAbove: 0.2771

# Answers when the model or the store does not. It never blocks.
rule:
  askAboveAmount: 2000000
  askFromPayments: 4 # in one hour, with this one

images:
  api: ghcr.io/hoangvu75/fraud-detection-api:a8dec5f779d8adf23570b9ac3eae3eb4feddafcf@sha256:71c10eab6223dcffb41eb160be8971078950dd594f2068216c728b4d0f654aa7
  serving: ghcr.io/hoangvu75/fraud-detection-training:ecc4fc44e46ee12b5c6d03d00d92e58d9deccfec@sha256:542e353d63ed5824a16ec1b14bf8501eed07e8fd5690414475f675a326c23c3f
"""


def test_update_only_changes_the_model() -> None:
    address = "s3://fraud-mlflow/2/night/artifacts/model.tar.gz"
    updated = propose.update(VALUES, "12", address, 0.02, 0.3)
    expected = VALUES.splitlines(keepends=True)
    # Five values change on only four lines because the version shares its line with the link.
    expected[3:7] = [
        "  version: 12 # http://mlflow.localhost/#/models/fraud/versions/12\n",
        f"  file: {address}\n",
        "  askAbove: 0.02\n",
        "  blockAbove: 0.3\n",
    ]
    assert updated == "".join(expected)


def test_keep_inline_comments_and_same_key_in_another_block() -> None:
    text = VALUES.replace("0.0198", "0.0198  # ask") + "other:\n  askAbove: 0.4\n"
    updated = propose.update(text, "2", "s3://new/model.tar.gz", 0.02, 0.3)
    assert "  askAbove: 0.02  # ask\n" in updated
    assert updated.endswith("other:\n  askAbove: 0.4\n")


@pytest.mark.parametrize("index", [3, 4, 5, 6])
@pytest.mark.parametrize("copies", [0, 2])
def test_missing_or_doubled_line(index: int, copies: int) -> None:
    lines = VALUES.splitlines(keepends=True)
    lines[index] *= copies
    with pytest.raises(ValueError, match="exactly one"):
        propose.update("".join(lines), "2", "s3://new/model.tar.gz", 0.02, 0.3)


def test_version_needs_its_link() -> None:
    text = VALUES.replace(" # http://mlflow.localhost/#/models/fraud/versions/1", "")
    with pytest.raises(ValueError, match="MLflow address"):
        propose.update(text, "2", "s3://new/model.tar.gz", 0.02, 0.3)


def test_not_worth_it(monkeypatch: pytest.MonkeyPatch) -> None:
    mlflow, git = Mock(), Mock()
    monkeypatch.setattr(propose, "mlflow", mlflow)
    monkeypatch.setattr(propose, "subprocess", git)
    monkeypatch.setattr(files, "read_json", lambda night, name: {"worth": False})
    with pytest.raises(ValueError, match="did not save enough"):
        propose.propose(date(2027, 1, 1))
    assert not mlflow.mock_calls and not git.mock_calls


def result(night: date, name: str) -> dict[str, Any]:
    assert name == "result.json"
    return {
        "worth": True,
        "run_id": f"run-{night}",
        "experiment_id": "4",
        "better_percent": 5.0,
        "new": {
            "ask_above": 0.02,
            "block_above": 0.3,
            "loss_million": 95.0,
            "stolen_million": 90.0,
            "honest_blocked": 10,
            "honest_asked": 200,
        },
        "running": {
            "version": 1,
            "ask_above": 0.0198,
            "block_above": 0.2771,
            "loss_million": 100.0,
            "stolen_million": 93.0,
            "honest_blocked": 20,
            "honest_asked": 200,
        },
    }


def test_push_to_bare_repository(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def git(*args: str) -> str:
        return subprocess.check_output(["git", *args], cwd=tmp_path, text=True)

    bare = tmp_path / "gitops.git"
    git("init", "--bare", "-b", "main", str(bare))
    git("init", "-b", "main")
    path = tmp_path / propose.VALUES
    path.parent.mkdir(parents=True)
    path.write_text(VALUES)
    git("add", propose.VALUES)
    git(
        "-c",
        "user.name=test",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-m",
        "Initial",
    )
    git("push", str(bare), "main")
    monkeypatch.setattr(propose, "REPOSITORY", bare.as_uri())
    monkeypatch.setattr(files, "read_json", result)
    mlflow = Mock()
    monkeypatch.setattr(propose, "mlflow", mlflow)
    versions: dict[str, SimpleNamespace] = {}

    def register(uri: str, name: str, *, tags: dict[str, str]) -> SimpleNamespace:
        run_id = uri.split("/")[1]
        version = SimpleNamespace(version=str(len(versions) + 2))
        versions[f"name = '{name}' AND run_id = '{run_id}'"] = version
        return version

    mlflow.register_model.side_effect = register
    mlflow.search_model_versions.side_effect = lambda filter_string: (
        [versions[filter_string]] if filter_string in versions else []
    )
    first, second = date(2026, 12, 30), date(2026, 12, 31)
    for night, version in [(first, "2"), (second, "3"), (second, "3")]:
        propose.propose(night)
        address = f"s3://fraud-mlflow/4/run-{night}/artifacts/model.tar.gz"
        branch = ("-C", str(bare))
        actual = git(*branch, "show", f"model/next:{propose.VALUES}")
        assert actual == propose.update(VALUES, version, address, 0.02, 0.3)
        assert git(*branch, "rev-parse", "model/next^") == git(
            *branch, "rev-parse", "main"
        )
        author = git(*branch, "log", "-1", "--format=%an <%ae>", "model/next")
        assert author.strip() == "nightly training <nightly@fraud-detection.invalid>"
        message = git(*branch, "log", "-1", "--format=%B", "model/next")
        assert (
            message.splitlines()[0]
            == f"Model fraud {version}, learned in the night of {night}"
        )
        assert "| Loss (million VND) | 100.000 | 95.000 |" in message
        assert "5.00% lower" in message and f"{propose.VERSIONS}{version}" in message
        if night == first:
            assert "2026-11-01 through 2026-11-30" in message

    assert mlflow.register_model.call_args_list == [
        call(
            f"runs:/run-{night}/model",
            "fraud",
            tags={"night": str(night), "ask_above": "0.02", "block_above": "0.3"},
        )
        for night in (first, second)
    ]
