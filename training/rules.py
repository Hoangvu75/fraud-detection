import os
from datetime import datetime

import mlflow
import pandas as pd

from lake import Lake
from score import score
from split import SPLIT, VIETNAM, check

# Each blocks every payment above its limit
RULES: dict[str, int | None] = {
    "let everything through": None,
    "above 10 million": 10_000_000,
    "above 5 million": 5_000_000,
    "above 2 million": 2_000_000,
}


def main() -> None:
    tracking = os.environ.get("MLFLOW_TRACKING_URI")
    if not tracking:
        raise RuntimeError("MLFLOW_TRACKING_URI is missing")
    as_of = datetime.now(VIETNAM)
    check(SPLIT, as_of)
    lake = Lake()
    exam_from, exam_to = SPLIT.bounds(SPLIT.exam_from, SPLIT.exam_to)
    payments = lake.payments_between(exam_from, exam_to, as_of)
    snapshots = lake.snapshots()
    mlflow.set_tracking_uri(tracking)
    mlflow.set_experiment("fraud")
    for name, limit in RULES.items():
        blocked = (
            pd.Series(False, index=payments.index)
            if limit is None
            else payments["amount"] > limit
        )
        metrics = score(payments["fraud"], blocked, payments["amount"])
        with mlflow.start_run(run_name=name):
            mlflow.set_tag("kind", "rule")
            mlflow.log_params(
                {
                    "limit": limit,
                    "exam_from": SPLIT.exam_from.isoformat(),
                    "exam_to": SPLIT.exam_to.isoformat(),
                    "as_of": as_of.isoformat(),
                    "payments_snapshot": snapshots["fraud.payments"],
                    "card_1h_snapshot": snapshots["fraud.card_1h"],
                    "complaints_snapshot": snapshots["fraud.complaints"],
                }
            )
            mlflow.log_metrics(metrics)
        print(
            f"{name}: recall {metrics['recall']:.3f}, "
            f"money_caught_million {metrics['money_caught_million']:.3f}"
        )


if __name__ == "__main__":
    main()
