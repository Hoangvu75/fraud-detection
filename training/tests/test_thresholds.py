import numpy as np
import pandas as pd
import pytest

from thresholds import MARKER, Costs, Data, cheapest, data, outcome, page


def test_fixed_limits_include_ties_in_the_lower_action() -> None:
    fraud = pd.Series([True, True, True, True, False, False, False])
    points = pd.Series([0.0, 0.2, 0.7, 0.8, 0.2, 0.7, 0.8])
    amount = pd.Series([1_000_000] * len(points))
    costs = Costs()
    assert outcome(fraud, points, amount, 0.2, 0.7, costs) == pytest.approx(
        {
            "stolen_million": 2.1,
            "honest_asked": 1,
            "honest_blocked": 1,
            "loss_million": 2.315,
        }
    )
    rule = {"honest_blocked": 0.0, "money_missed_million": 4.0}
    ask, block, loss = cheapest(data(fraud, points, amount, rule), costs)
    assert outcome(fraud, points, amount, ask, block, costs)["loss_million"] == loss


def test_counts_strictly_above_each_level() -> None:
    fraud = pd.Series([False, True, False, True, False])
    points = pd.Series([0.5, 0.5, 0.6, 0.4, 0.002])
    amount = pd.Series([1_000_000, 2_000_000, 3_000_000, 4_000_000, 500_000])
    rule = {"honest_blocked": 1.0, "money_missed_million": 2.0}
    result = data(fraud, points, amount, rule)
    assert result["payments"] == 5
    assert result["frauds"] == 2
    assert result["fraud_money"] == 6.0
    assert result["honest_blocked"] == 1.0
    assert result["money_missed_million"] == 2.0
    assert result["levels"][0] == 0.0
    assert result["levels"][-1] == 1.0
    assert result["levels"] == sorted(set(result["levels"]))
    for i, level in enumerate(result["levels"]):
        higher = points > level
        assert result["honest"][i] == int((~fraud & higher).sum())
        assert result["fraud_above"][i] == int((fraud & higher).sum())
        stolen = float(amount[fraud & higher].sum()) / 1_000_000
        assert result["fraud_million"][i] == stolen
    at_half = result["levels"].index(0.5)
    assert result["honest"][at_half] == 1
    assert result["fraud_above"][at_half] == 0
    assert result["fraud_million"][at_half] == 0.0


def test_marker_is_gone_from_the_page() -> None:
    fraud = pd.Series([True, False])
    points = pd.Series([0.8, 0.2])
    amount = pd.Series([3_000_000, 1_000_000])
    html = page(
        fraud,
        points,
        amount,
        {"honest_blocked": 0.0, "money_missed_million": 0.0},
    )
    assert MARKER not in html
    assert '"payments": 2' in html
    assert '"honest_blocked": 200000' in html


def slow_cheapest(table: Data, costs: Costs) -> tuple[float, float, float]:
    levels = table["levels"]
    honest = table["honest"]
    stolen = table["fraud_million"]
    best = float("inf")
    ask_level = 0.0
    block_level = 0.0
    blocked_money = costs.honest_blocked / 1_000_000
    asked_money = costs.honest_asked / 1_000_000
    for ask in range(len(levels)):
        for block in range(ask, len(levels)):
            asked = honest[ask] - honest[block]
            loss = (
                table["fraud_money"]
                - stolen[ask]
                + costs.thief_passes * (stolen[ask] - stolen[block])
                + asked_money * asked
                + costs.gives_up * blocked_money * asked
                + blocked_money * honest[block]
            )
            if loss < best:
                best = loss
                ask_level = float(levels[ask])
                block_level = float(levels[block])
    return ask_level, block_level, best


def test_cheapest_matches_a_slow_loop() -> None:
    rng = np.random.default_rng(7)
    n = 40
    fraud = pd.Series(rng.random(n) < 0.2)
    points = pd.Series(rng.random(n))
    amount = pd.Series(rng.integers(50_000, 2_000_000, size=n))
    table = data(
        fraud,
        points,
        amount,
        {"honest_blocked": 3.0, "money_missed_million": 1.5},
    )
    costs = Costs()
    assert cheapest(table, costs) == slow_cheapest(table, costs)
    ask, block, loss = cheapest(table, costs)
    assert outcome(fraud, points, amount, ask, block, costs)["loss_million"] == loss
