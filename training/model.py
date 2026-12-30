from datetime import datetime

import mlflow
import mlflow.lightgbm
import pandas as pd

from exam import exam_params, open_mlflow
from lake import Lake
from learn import FEATURES, SETTINGS, learn
from rules import RULES
from score import limit_for, score
from split import SPLIT, VIETNAM, check
from thresholds import page


def main() -> None:
    open_mlflow()
    as_of = datetime.now(VIETNAM)
    check(SPLIT, as_of)
    lake = Lake()
    learn_from, learn_to = SPLIT.bounds(SPLIT.learn_from, SPLIT.learn_to)
    exam_from, exam_to = SPLIT.bounds(SPLIT.exam_from, SPLIT.exam_to)
    # On the morning the exam starts, only complaints that had already arrived.
    learning = lake.payments_between(learn_from, learn_to, exam_from)
    learning = learning.sort_values(["paid_at", "payment_id"])
    exam = lake.payments_between(exam_from, exam_to, as_of)
    booster = learn(learning, SETTINGS)
    points = pd.Series(booster.predict(exam[FEATURES]), index=exam.index)
    rule_limit = RULES["above 5 million"]
    assert rule_limit is not None
    rule_blocked = exam["amount"] > rule_limit
    rule_metrics = score(exam["fraud"], rule_blocked, exam["amount"])
    honest_allowed = rule_metrics["honest_blocked"]
    limit = limit_for(exam["fraud"], points, honest_allowed)
    blocked = points > limit
    metrics = score(exam["fraud"], blocked, exam["amount"])
    snapshots = lake.snapshots()
    with mlflow.start_run(run_name="first model"):
        mlflow.set_tag("kind", "model")
        mlflow.log_params(
            {
                **SETTINGS,
                "features": ", ".join(FEATURES),
                "learn_from": SPLIT.learn_from.isoformat(),
                "learn_to": SPLIT.learn_to.isoformat(),
                "honest_allowed": honest_allowed,
                "limit": limit,
                **exam_params(as_of, snapshots),
            }
        )
        mlflow.log_metrics(metrics)
        mlflow.log_text(
            page(exam["fraud"], points, exam["amount"], rule_metrics),
            "thresholds.html",
        )
        mlflow.lightgbm.log_model(
            booster, name="model", input_example=exam[FEATURES].head()
        )
    print(
        f"above 5 million: recall {rule_metrics['recall']:.3f}, "
        f"honest_blocked {rule_metrics['honest_blocked']:.0f}"
    )
    print(
        f"first model: recall {metrics['recall']:.3f}, "
        f"honest_blocked {metrics['honest_blocked']:.0f}"
    )


if __name__ == "__main__":
    main()
