import lightgbm as lgb
import pandas as pd

from learn import FEATURES, SETTINGS, learn


def test_only_non_unit_weights_change_the_model() -> None:
    table = pd.DataFrame(
        {
            "payments_now": [1, 2, 3, 4] * 100,
            "amount_now": [10, 20, 30, 40] * 100,
            "amount": 10,
            "times_usual": 1.0,
            "known_shop": 0,
            "fraud": [False, False, False, True] * 100,
            "weight": 1,
        }
    )
    model = learn(table, SETTINGS)
    original = lgb.train(
        model.params.copy(), lgb.Dataset(table[FEATURES], table["fraud"])
    )
    assert model.model_to_string() == original.model_to_string()

    table.loc[3, "weight"] = 20
    weighted = learn(table, SETTINGS)
    assert weighted.model_to_string() != original.model_to_string()
