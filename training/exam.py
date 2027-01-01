import os
import sys
import tarfile
from dataclasses import asdict
from datetime import date
from io import BytesIO

import lightgbm as lgb
import mlflow
import mlflow.lightgbm
import pandas as pd

import files
from learn import FEATURES, SETTINGS
from score import limit_for, score
from thresholds import Costs, cheapest, data, page

RULE_LIMIT = 5_000_000


def read_model(archive: bytes) -> lgb.Booster:
    with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as tar:
        member = tar.extractfile("model.txt")
        if member is None:
            raise ValueError("model.txt is not a file.")
        model = lgb.Booster(model_str=member.read().decode())
    if model.feature_name() != FEATURES:
        raise ValueError(f"Expected features {FEATURES}, got {model.feature_name()}.")
    return model


def exam(night: date, model_file: str) -> None:
    table = files.read_table(night, "exam/payments.parquet")
    gathered = files.read_json(night, "gathered.json")
    model = read_model(files.read_bytes(model_file))
    fraud, amount = table["fraud"], table["amount"]
    points = pd.Series(model.predict(table[FEATURES]), index=table.index)
    rule = score(fraud, amount > RULE_LIMIT, amount)
    limit = limit_for(fraud, points, rule["honest_blocked"])
    metrics = score(fraud, points > limit, amount)
    costs = Costs()
    ask, block, loss = cheapest(data(fraud, points, amount, rule), costs)

    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    mlflow.set_experiment("fraud")
    with mlflow.start_run(
        run_name=f"night {night}", tags={"kind": "model", "night": str(night)}
    ):
        mlflow.log_params(
            {
                **SETTINGS,
                **gathered,
                "model_file": model_file,
                "features": ", ".join(FEATURES),
                "honest_allowed": rule["honest_blocked"],
                "limit": limit,
                "ask_above": ask,
                "block_above": block,
                **{f"cost_{key}": value for key, value in asdict(costs).items()},
            }
        )
        mlflow.log_metrics({**metrics, "loss_million": loss})
        mlflow.log_text(page(fraud, points, amount, rule), "thresholds.html")
        mlflow.lightgbm.log_model(
            model, name="model", input_example=table[FEATURES].head()
        )

    for name, result in (("above 5 million", rule), ("model", metrics)):
        print(
            f"{name}: recall {result['recall']:.3f}, honest_blocked {result['honest_blocked']:.0f}"
        )
    print(f"ask_above {ask}, block_above {block}, loss_million {loss:.3f}")


if __name__ == "__main__":
    exam(date.fromisoformat(sys.argv[1]), sys.argv[2])
