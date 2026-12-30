from datetime import datetime

import mlflow
import pandas as pd

from exam import exam_params, open_mlflow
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
    open_mlflow()
    as_of = datetime.now(VIETNAM)
    check(SPLIT, as_of)
    lake = Lake()
    exam_from, exam_to = SPLIT.bounds(SPLIT.exam_from, SPLIT.exam_to)
    payments = lake.payments_between(exam_from, exam_to, as_of)
    snapshots = lake.snapshots()
    for name, limit in RULES.items():
        blocked = (
            pd.Series(False, index=payments.index)
            if limit is None
            else payments["amount"] > limit
        )
        metrics = score(payments["fraud"], blocked, payments["amount"])
        with mlflow.start_run(run_name=name):
            mlflow.set_tag("kind", "rule")
            mlflow.log_params({"limit": limit, **exam_params(as_of, snapshots)})
            mlflow.log_metrics(metrics)
        print(
            f"{name}: recall {metrics['recall']:.3f}, "
            f"money_caught_million {metrics['money_caught_million']:.3f}"
        )


if __name__ == "__main__":
    main()
