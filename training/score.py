import pandas as pd


def score(fraud: pd.Series, blocked: pd.Series, amount: pd.Series) -> dict[str, float]:
    fraud = fraud.astype(bool)
    blocked = blocked.astype(bool)
    caught = fraud & blocked
    missed = fraud & ~blocked
    frauds = float(fraud.sum())
    fraud_caught = float(caught.sum())
    result: dict[str, float] = {
        "frauds": frauds,
        "fraud_caught": fraud_caught,
        "fraud_missed": float(missed.sum()),
        "honest_blocked": float((~fraud & blocked).sum()),
        "recall": fraud_caught / frauds if frauds else 0.0,
        "money_caught_million": float(amount[caught].sum()) / 1_000_000,
        "money_missed_million": float(amount[missed].sum()) / 1_000_000,
    }
    blocked_count = float(blocked.sum())
    if blocked_count:
        result["precision"] = fraud_caught / blocked_count
    return result


def limit_for(fraud: pd.Series, points: pd.Series, honest_allowed: float) -> float:
    honest = ~fraud.astype(bool)
    if honest_allowed >= float(honest.sum()):
        return float(points.min()) - 1.0
    honest_at = honest.astype(int).groupby(points).sum().sort_index(ascending=False)
    honest_above = honest_at.cumsum() - honest_at
    allowed = honest_above[honest_above <= honest_allowed]
    return float(allowed.index.min())
