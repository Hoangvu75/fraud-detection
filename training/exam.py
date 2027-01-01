import os
import sys
import tarfile
from dataclasses import asdict
from datetime import date
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

import lightgbm as lgb
import mlflow
import mlflow.lightgbm
import pandas as pd
import yaml

import files
from learn import FEATURES, SETTINGS
from score import limit_for, score
from thresholds import Costs, cheapest, data, outcome, page

RULE_LIMIT = 5_000_000
VALUES = "https://raw.githubusercontent.com/Hoangvu75/fraud-detection-gitops/main/platform/decision/values.yaml"
# Across nights the same training varied by 1–2.5% by luck, while a real improvement saved 6–8% (docs/notes/nightly.md).
MIN_BETTER = 0.03


def worth(new: float, running: float) -> bool:
    return new <= (1 - MIN_BETTER) * running


def read_model(archive: bytes, *, running: bool = False) -> lgb.Booster:
    with tarfile.open(fileobj=BytesIO(archive), mode="r:gz") as tar:
        member = tar.extractfile("model.txt")
        if member is None:
            raise ValueError("model.txt is not a file.")
        model = lgb.Booster(model_str=member.read().decode())
    if not running and model.feature_name() != FEATURES:
        raise ValueError(f"Expected features {FEATURES}, got {model.feature_name()}.")
    return model


def running_model(table: pd.DataFrame, costs: Costs) -> dict[str, float]:
    with urlopen(VALUES, timeout=30) as response:
        config = yaml.safe_load(response)["model"]
    model = read_model(files.read_bytes(config["file"]), running=True)
    columns = model.feature_name()
    for column in columns:
        if column not in table:
            raise ValueError(
                f"The running model needs column {column}, missing from the exam table."
            )
    points = pd.Series(model.predict(table[columns]), index=table.index)
    ask, block = config["askAbove"], config["blockAbove"]
    return {
        "version": config["version"],
        "ask_above": ask,
        "block_above": block,
        **outcome(table["fraud"], points, table["amount"], ask, block, costs),
    }


def exam(night: date, model_file: str) -> None:
    table = files.read_table(night, "exam/payments.parquet")
    # Each sampled answer stands for several payments in both models' scores and costs.
    table = table.loc[table.index.repeat(table["weight"])].reset_index(drop=True)
    gathered = files.read_json(night, "gathered.json")
    archive = files.read_bytes(model_file)
    model = read_model(archive)
    fraud, amount = table["fraud"], table["amount"]
    points = pd.Series(model.predict(table[FEATURES]), index=table.index)
    rule = score(fraud, amount > RULE_LIMIT, amount)
    limit = limit_for(fraud, points, rule["honest_blocked"])
    metrics = score(fraud, points > limit, amount)
    costs = Costs()
    ask, block, loss = cheapest(data(fraud, points, amount, rule), costs)
    new = outcome(fraud, points, amount, ask, block, costs)
    running = running_model(table, costs)
    previous = running["loss_million"]
    better = 100 * (previous - loss) / previous if previous else 0.0

    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    mlflow.set_experiment("fraud")
    with mlflow.start_run(
        run_name=f"night {night}", tags={"kind": "model", "night": str(night)}
    ) as run:
        mlflow.log_params(
            {
                **SETTINGS,
                **gathered,
                "model_file": model_file,
                "running_version": running["version"],
                "features": ", ".join(FEATURES),
                "honest_allowed": rule["honest_blocked"],
                "limit": limit,
                "ask_above": ask,
                "block_above": block,
                **{f"cost_{key}": value for key, value in asdict(costs).items()},
            }
        )
        mlflow.log_metrics(
            {
                **metrics,
                "loss_million": loss,
                "running_loss_million": previous,
                "better_percent": better,
            }
        )
        with TemporaryDirectory() as folder:
            path = Path(folder, "model.tar.gz")
            path.write_bytes(archive)
            mlflow.log_artifact(str(path))
        mlflow.log_text(page(fraud, points, amount, rule), "thresholds.html")
        mlflow.lightgbm.log_model(
            model, name="model", input_example=table[FEATURES].head()
        )

    files.write_json(
        night,
        "result.json",
        {
            "run_id": run.info.run_id,
            "experiment_id": run.info.experiment_id,
            "worth": worth(loss, previous),
            "better_percent": better,
            "new": {"ask_above": ask, "block_above": block, **new},
            "running": running,
        },
    )
    for name, result in (("above 5 million", rule), ("model", metrics)):
        print(
            f"{name}: recall {result['recall']:.3f}, honest_blocked {result['honest_blocked']:.0f}"
        )
    print(f"ask_above {ask}, block_above {block}, loss_million {loss:.3f}")
    print(
        f"New loss {loss:.3f} vs running version {running['version']} loss {previous:.3f} million, {better:+.2f}% better"
    )


if __name__ == "__main__":
    exam(date.fromisoformat(sys.argv[1]), sys.argv[2])
