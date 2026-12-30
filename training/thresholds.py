import json
from pathlib import Path
from typing import TypedDict

import numpy as np
import pandas as pd

MARKER = "__DATA__"


class Data(TypedDict):
    payments: int
    frauds: int
    levels: list[float]
    honest: list[int]
    fraud_above: list[int]
    fraud_million: list[float]
    fraud_money: float
    honest_blocked: float
    money_missed_million: float


def levels() -> list[float]:
    raw = np.concatenate(
        [[0.0], np.geomspace(0.002, 0.5, 160), np.linspace(0.5, 0.99, 51)[1:], [1.0]]
    )
    return [float(level) for level in np.unique(np.round(raw, 4))]


def suffix(values: np.ndarray, order: np.ndarray, at: np.ndarray) -> np.ndarray:
    tail = np.empty(len(values) + 1)
    tail[-1] = 0.0
    tail[:-1] = np.cumsum(values[order][::-1])[::-1]
    counted: np.ndarray = tail[at]
    return counted


def data(
    fraud: pd.Series,
    points: pd.Series,
    amount: pd.Series,
    rule: dict[str, float],
) -> Data:
    stolen = fraud.to_numpy(dtype=bool)
    scores = points.to_numpy(dtype=float)
    money = amount.to_numpy(dtype=float)
    order = np.argsort(scores)
    cuts = np.array(levels())
    # Equal points sit on the level, so only strictly higher scores count.
    at = np.searchsorted(scores[order], cuts, side="right")
    return {
        "payments": len(stolen),
        "frauds": int(stolen.sum()),
        "levels": [float(level) for level in cuts],
        "honest": [int(n) for n in suffix(~stolen, order, at)],
        "fraud_above": [int(n) for n in suffix(stolen, order, at)],
        "fraud_million": [
            float(n) for n in suffix(stolen * money, order, at) / 1_000_000
        ],
        "fraud_money": float(money[stolen].sum()) / 1_000_000,
        "honest_blocked": rule["honest_blocked"],
        "money_missed_million": rule["money_missed_million"],
    }


def page(
    fraud: pd.Series,
    points: pd.Series,
    amount: pd.Series,
    rule: dict[str, float],
) -> str:
    html = Path(__file__).with_name("thresholds.html").read_text()
    return html.replace(MARKER, json.dumps(data(fraud, points, amount, rule)))
