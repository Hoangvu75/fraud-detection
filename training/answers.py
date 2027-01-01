from math import fsum

import pandas as pd


def latest_by_payment(rows: pd.DataFrame, time: str) -> pd.DataFrame:
    return (
        rows.sort_values(time, kind="stable")
        .drop_duplicates("payment_id", keep="last")
        .set_index("payment_id")
    )


def answers(
    payments: pd.DataFrame,
    complaints: pd.DataFrame,
    decisions: pd.DataFrame,
    confirmations: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, int | float]]:
    latest = latest_by_payment(decisions, "decided_at")
    replies = latest_by_payment(confirmations, "answered_at")
    rows = payments[["payment_id"]].join(latest, on="payment_id")
    confirmed = rows["payment_id"].map(replies["confirmed"])
    answer = rows["answer"].fillna("pass")
    asked = answer == "ask"
    blocked = answer == "block"
    no_reply = asked & confirmed.isna()
    rate = rows["ask_one_in"].astype("Int64").fillna(0)
    would_block = (
        (rows["decided_by"] == "model")
        & (rows["points"] > rows["block_above"])
        & (rate > 0)
    )
    instead = asked & would_block
    counts = {
        "would_block": int(would_block.sum()),
        "asked_instead": int(instead.sum()),
        "expected_asked_instead": fsum(1 / rate[would_block]),
        "no_reply": int(no_reply.sum()),
        "blocked_unknown": int((blocked & (rate == 0)).sum()),
    }

    complained = rows["payment_id"].isin(complaints["payment_id"])
    fraud = complained | (asked & confirmed.eq(False))
    weight = rate.where(instead, 1).astype("int64")
    table = payments.assign(fraud=fraud, weight=weight)
    return table.loc[~(blocked | no_reply)], counts
