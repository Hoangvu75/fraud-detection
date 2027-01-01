from typing import Any

import lightgbm as lgb
import pandas as pd

FEATURES = ["payments_now", "amount_now", "amount", "times_usual", "known_shop"]
LABEL = "fraud"
# Chosen on the last ten days of the learning period, never on the exam.
SETTINGS: dict[str, Any] = {
    "num_leaves": 15,
    "min_data_in_leaf": 100,
    "learning_rate": 0.05,
    "num_iterations": 100,
}


def learn(payments: pd.DataFrame, settings: dict[str, Any]) -> lgb.Booster:
    data = lgb.Dataset(payments[FEATURES], payments[LABEL], weight=payments["weight"])
    return lgb.train(
        {
            "objective": "binary",
            "deterministic": True,
            "force_col_wise": True,
            # The training machine has two. More threads than free cores slow each other down a lot.
            "num_threads": 2,
            "verbosity": -1,
            **settings,
        },
        data,
    )
