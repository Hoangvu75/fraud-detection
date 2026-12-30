import pandas as pd

from score import limit_for, score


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


def test_limit_for_ties() -> None:
    fraud = pd.Series([False, False, False, False, True])
    points = pd.Series([0.9, 0.8, 0.8, 0.7, 0.6])
    limit = limit_for(fraud, points, 2)
    blocked = points > limit
    assert limit == 0.8
    assert int((blocked & ~fraud).sum()) == 1
    assert int((blocked & ~fraud).sum()) <= 2


def test_limit_for_no_honest_allowed() -> None:
    fraud = pd.Series([True, False, True, False])
    points = pd.Series([0.9, 0.7, 0.6, 0.4])
    limit = limit_for(fraud, points, 0)
    blocked = points > limit
    assert limit == 0.7
    assert not bool((blocked & ~fraud).any())
    assert blocked.tolist() == [True, False, False, False]


def test_limit_for_allows_every_honest() -> None:
    fraud = pd.Series([True, False, False])
    points = pd.Series([0.5, 0.2, 0.1])
    for honest_allowed in (2, 5):
        limit = limit_for(fraud, points, honest_allowed)
        assert limit < float(points.min())
        assert bool((points > limit).all())
