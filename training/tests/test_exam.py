import tarfile
from datetime import date
from io import BytesIO
from unittest.mock import MagicMock

import lightgbm as lgb
import pandas as pd
import pytest

import exam
from learn import FEATURES, SETTINGS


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


def test_exam_logs_the_archived_model_without_registration(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    night = date(2026, 12, 30)
    address = "s3://another-bucket/output/model.tar.gz"
    gathered = {"as_of": "2026-12-30T00:00:00+07:00", "payments_snapshot": "1"}
    files, mlflow = MagicMock(), MagicMock()
    files.read_bytes.return_value = archive(FEATURES)
    files.read_json.return_value = gathered
    files.read_table.return_value = payments()
    monkeypatch.setattr(exam, "files", files)
    monkeypatch.setattr(exam, "mlflow", mlflow)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow")

    exam.exam(night, address)
    files.read_bytes.assert_called_once_with(address)
    files.read_json.assert_called_once_with(night, "gathered.json")
    files.read_table.assert_called_once_with(night, "exam/payments.parquet")
    mlflow.start_run.assert_called_once_with(
        run_name=f"night {night}", tags={"kind": "model", "night": str(night)}
    )
    params = mlflow.log_params.call_args.args[0]
    assert {**SETTINGS, **gathered, "model_file": address}.items() <= params.items()
    assert params["honest_allowed"] == 1
    assert "loss_million" in mlflow.log_metrics.call_args.args[0]
    assert mlflow.log_text.call_args.args[1] == "thresholds.html"
    logged = mlflow.lightgbm.log_model.call_args
    assert logged.args[0].feature_name() == FEATURES
    assert "registered_model_name" not in logged.kwargs
    assert len(capsys.readouterr().out.splitlines()) == 3
