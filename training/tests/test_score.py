import pandas as pd

from score import score


def test_mixed_payments() -> None:
    fraud = pd.Series([True, True, False, False])
    blocked = pd.Series([True, False, True, False])
    amount = pd.Series([5_000_000, 3_000_000, 2_000_000, 1_000_000])
    result = score(fraud, blocked, amount)
    assert result["frauds"] == 2
    assert result["fraud_caught"] == 1
    assert result["fraud_missed"] == 1
    assert result["honest_blocked"] == 1
    assert result["recall"] == 0.5
    assert result["precision"] == 0.5
    assert result["money_caught_million"] == 5.0
    assert result["money_missed_million"] == 3.0


def test_precision_left_out_when_nothing_blocked() -> None:
    fraud = pd.Series([True, False])
    blocked = pd.Series([False, False])
    amount = pd.Series([4_000_000, 1_000_000])
    result = score(fraud, blocked, amount)
    assert "precision" not in result
    assert result["recall"] == 0.0
    assert result["fraud_missed"] == 1
    assert result["money_missed_million"] == 4.0
