import json
import tarfile
from datetime import date
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, call

import lightgbm as lgb
import pandas as pd
import pytest

import exam
import files as storage
from learn import FEATURES, SETTINGS
from thresholds import Costs


def payments() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "payments_now": [1, 2, 3, 4],
            "amount_now": [10, 20, 6_000_020, 13_000_020],
            "amount": [10, 10, 6_000_000, 7_000_000],
            "fraud": [False, True, False, True],
        }
    )


def archive(features: list[str]) -> bytes:
    table = payments()
    model = lgb.train(
        {
            "objective": "binary",
            "min_data_in_leaf": 1,
            "num_threads": 1,
            "verbosity": -1,
        },
        lgb.Dataset(table[features], table["fraud"]),
        num_boost_round=1,
    )
    output = BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as tar:
        tar.addfile(tarfile.TarInfo("other.txt"))
        payload = model.model_to_string().encode()
        member = tarfile.TarInfo("model.txt")
        member.size = len(payload)
        tar.addfile(member, BytesIO(payload))
    return output.getvalue()


def test_wrong_feature_order_is_rejected() -> None:
    with pytest.raises(ValueError, match="Expected features"):
        exam.read_model(archive(FEATURES[::-1]))


@pytest.mark.parametrize(
    ("loss", "worth"), [(97.0, True), (97.00001, False), (96.99999, True)]
)
def test_three_percent_cutoff(loss: float, worth: bool) -> None:
    assert exam.worth(loss, 100.0) is worth


@pytest.fixture
def running(monkeypatch: pytest.MonkeyPatch) -> None:
    values = b"""model:
  version: 7
  file: s3://fraud-mlflow/running/model.tar.gz
  askAbove: 0.0
  blockAbove: 1.0
"""
    monkeypatch.setattr(exam, "urlopen", lambda url, timeout: BytesIO(values))


def test_missing_running_feature_names_the_column(
    running: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(storage, "read_bytes", lambda address: archive(["amount_now"]))
    with pytest.raises(ValueError, match="running model needs column amount_now"):
        exam.running_model(payments().drop(columns="amount_now"), Costs())


def test_exam_logs_the_archived_model_without_registration(
    running: None, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    night = date(2026, 12, 30)
    address = "s3://another-bucket/output/model.tar.gz"
    gathered = {"as_of": "2026-12-30T00:00:00+07:00", "payments_snapshot": "1"}
    files, mlflow = MagicMock(wraps=storage), MagicMock()
    saved = MagicMock()
    monkeypatch.setattr(storage, "write", saved)
    new = archive(FEATURES)
    files.read_bytes.side_effect = [new, archive(["amount"])]
    files.read_json.return_value = gathered
    files.read_table.return_value = payments()
    monkeypatch.setattr(exam, "files", files)
    monkeypatch.setattr(exam, "mlflow", mlflow)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow")
    info = mlflow.start_run.return_value.__enter__.return_value.info
    info.run_id, info.experiment_id = "night-run", "1"
    artifacts: dict[str, bytes] = {}

    def save(path: str) -> None:
        artifacts[Path(path).name] = Path(path).read_bytes()

    mlflow.log_artifact.side_effect = save

    exam.exam(night, address)
    assert files.read_bytes.call_args_list == [
        call(address),
        call("s3://fraud-mlflow/running/model.tar.gz"),
    ]
    files.read_json.assert_called_once_with(night, "gathered.json")
    files.read_table.assert_called_once_with(night, "exam/payments.parquet")
    mlflow.start_run.assert_called_once_with(
        run_name=f"night {night}", tags={"kind": "model", "night": str(night)}
    )
    params = mlflow.log_params.call_args.args[0]
    assert {**SETTINGS, **gathered, "model_file": address}.items() <= params.items()
    assert params["honest_allowed"] == 1
    assert params["running_version"] == 7
    assert artifacts == {"model.tar.gz": new}
    metrics = mlflow.log_metrics.call_args.args[0]
    assert metrics["running_loss_million"] == pytest.approx(0.730001)
    assert metrics["better_percent"] == pytest.approx(
        100 * (1 - metrics["loss_million"] / 0.730001)
    )
    assert saved.call_args.args[:2] == (night, "result.json")
    result = json.loads(saved.call_args.args[2])
    assert result["run_id"] == "night-run" and result["experiment_id"] == "1"
    assert result["new"]["loss_million"] == metrics["loss_million"]
    assert result["new"]["ask_above"] == params["ask_above"]
    assert result["new"]["block_above"] == params["block_above"]
    assert result["worth"] is (metrics["loss_million"] <= 0.97 * 0.730001)
    assert result["better_percent"] == metrics["better_percent"]
    assert result["running"] == pytest.approx(
        {
            "version": 7,
            "ask_above": 0.0,
            "block_above": 1.0,
            "honest_asked": 2,
            "honest_blocked": 0,
            "stolen_million": 0.700001,
            "loss_million": 0.730001,
        }
    )
    assert mlflow.log_text.call_args.args[1] == "thresholds.html"
    logged = mlflow.lightgbm.log_model.call_args
    assert logged.args[0].feature_name() == FEATURES
    assert "registered_model_name" not in logged.kwargs
    assert len(capsys.readouterr().out.splitlines()) == 4
