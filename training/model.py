import gzip
import io
import tarfile
import tempfile
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import lightgbm as lgb
import mlflow
import mlflow.lightgbm
import pandas as pd
from card_now import for_learning, open_store

from exam import exam_params, open_mlflow
from lake import Lake
from learn import FEATURES, SETTINGS, learn
from rules import RULES
from score import limit_for, score
from split import SPLIT, VIETNAM, check
from thresholds import Costs, cheapest, data, page


def sagemaker_file(booster: lgb.Booster, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    model = folder / "model.txt"
    booster.save_model(str(model))
    payload = model.read_bytes()
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        info = tarfile.TarInfo("model.txt")
        info.size = len(payload)
        info.mtime = 0
        info.mode = 0o644
        info.uid = 0
        info.gid = 0
        info.uname = ""
        info.gname = ""
        tar.addfile(info, io.BytesIO(payload))
    archive = folder / "model.tar.gz"
    # SageMaker reads this file; time and user in the headers would change the bytes.
    with (
        archive.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed,
    ):
        compressed.write(packed.getvalue())
    return archive


def main() -> None:
    open_mlflow()
    as_of = datetime.now(VIETNAM)
    check(SPLIT, as_of)
    lake = Lake()
    store = open_store()
    learn_from, learn_to = SPLIT.bounds(SPLIT.learn_from, SPLIT.learn_to)
    exam_from, exam_to = SPLIT.bounds(SPLIT.exam_from, SPLIT.exam_to)
    # On the morning the exam starts, only complaints that had already arrived.
    learning = lake.payments_between(learn_from, learn_to, exam_from)
    learning = learning.sort_values(["paid_at", "payment_id"])
    exam = lake.payments_between(exam_from, exam_to, as_of)
    learning_numbers = for_learning(store, learning)
    exam_numbers = for_learning(store, exam)
    booster = learn(learning_numbers.assign(fraud=learning["fraud"]), SETTINGS)
    points = pd.Series(booster.predict(exam_numbers[FEATURES]), index=exam.index)
    rule_limit = RULES["above 5 million"]
    assert rule_limit is not None
    rule_blocked = exam["amount"] > rule_limit
    rule_metrics = score(exam["fraud"], rule_blocked, exam["amount"])
    honest_allowed = rule_metrics["honest_blocked"]
    limit = limit_for(exam["fraud"], points, honest_allowed)
    blocked = points > limit
    metrics = score(exam["fraud"], blocked, exam["amount"])
    snapshots = lake.snapshots()
    costs = Costs()
    ask_above, block_above, loss_million = cheapest(
        data(exam["fraud"], points, exam["amount"], rule_metrics), costs
    )
    with mlflow.start_run(run_name="numbers as served"):
        mlflow.set_tag("kind", "model")
        mlflow.log_params(
            {
                **SETTINGS,
                "features": ", ".join(FEATURES),
                "learn_from": SPLIT.learn_from.isoformat(),
                "learn_to": SPLIT.learn_to.isoformat(),
                "honest_allowed": honest_allowed,
                "limit": limit,
                "ask_above": ask_above,
                "block_above": block_above,
                **{f"cost_{name}": value for name, value in asdict(costs).items()},
                **exam_params(as_of, snapshots),
            }
        )
        mlflow.log_metrics({**metrics, "loss_million": loss_million})
        mlflow.log_text(
            page(exam["fraud"], points, exam["amount"], rule_metrics),
            "thresholds.html",
        )
        logged = mlflow.lightgbm.log_model(
            booster,
            name="model",
            input_example=exam_numbers[FEATURES].head(),
            registered_model_name="fraud",
        )
        with tempfile.TemporaryDirectory() as folder:
            mlflow.log_artifact(str(sagemaker_file(booster, Path(folder))))
        version = logged.registered_model_version
        if version is None:
            raise RuntimeError("the model was not registered")
        mlflow.set_model_version_tag("fraud", str(version), "ask_above", str(ask_above))
        mlflow.set_model_version_tag(
            "fraud", str(version), "block_above", str(block_above)
        )
    print(
        f"above 5 million: recall {rule_metrics['recall']:.3f}, "
        f"honest_blocked {rule_metrics['honest_blocked']:.0f}"
    )
    print(
        f"numbers as served: recall {metrics['recall']:.3f}, "
        f"honest_blocked {metrics['honest_blocked']:.0f}"
    )
    print(
        f"ask_above {ask_above}, block_above {block_above}, loss_million {loss_million}"
    )


if __name__ == "__main__":
    main()
