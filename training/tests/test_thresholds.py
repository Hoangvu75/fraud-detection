import pandas as pd

from thresholds import MARKER, data, page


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
