import os
from datetime import datetime

import mlflow

from split import SPLIT


def open_mlflow() -> None:
    tracking = os.environ.get("MLFLOW_TRACKING_URI")
    if not tracking:
        raise RuntimeError("MLFLOW_TRACKING_URI is missing")
    mlflow.set_tracking_uri(tracking)
    mlflow.set_experiment("fraud")


def exam_params(as_of: datetime, snapshots: dict[str, str]) -> dict[str, str]:
    return {
        "exam_from": SPLIT.exam_from.isoformat(),
        "exam_to": SPLIT.exam_to.isoformat(),
        "as_of": as_of.isoformat(),
        "payments_snapshot": snapshots["fraud.payments"],
        "card_1h_snapshot": snapshots["fraud.card_1h"],
        "complaints_snapshot": snapshots["fraud.complaints"],
    }
