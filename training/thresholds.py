import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TypedDict

import numpy as np
import pandas as pd

MARKER = "__DATA__"


@dataclass(frozen=True)
class Costs:
    honest_blocked: int = 200_000
    honest_asked: int = 5_000
    gives_up: float = 0.05
    thief_passes: float = 0.10

    def loss[Number: (float, np.ndarray)](
        self, stolen: Number, asked: Number, blocked: Number
    ) -> Number:
        block = self.honest_blocked / 1_000_000
        total: Number = (
            stolen
            + self.honest_asked / 1_000_000 * asked
            + self.gives_up * block * asked
            + block * blocked
        )
        return total


def outcome(
    fraud: pd.Series,
    points: pd.Series,
    amount: pd.Series,
    ask: float,
    block: float,
    costs: Costs,
) -> dict[str, float]:
    fraud = fraud.astype(bool)
    above_ask, above_block = points > ask, points > block
    blocked = int((~fraud & above_block).sum())
    asked = int((~fraud & above_ask).sum()) - blocked
    total = float(amount[fraud].sum()) / 1_000_000
    checked = float(amount[fraud & above_ask].sum()) / 1_000_000
    stopped = float(amount[fraud & above_block].sum()) / 1_000_000
    stolen = total - checked + costs.thief_passes * (checked - stopped)
    return {
        "loss_million": costs.loss(stolen, asked, blocked),
        "stolen_million": stolen,
        "honest_blocked": blocked,
        "honest_asked": asked,
    }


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
    costs: dict[str, float]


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
        "costs": asdict(Costs()),
    }


def cheapest(data: Data, costs: Costs) -> tuple[float, float, float]:
    levels = np.asarray(data["levels"], dtype=float)
    honest = np.asarray(data["honest"], dtype=float)
    stolen = np.asarray(data["fraud_million"], dtype=float)
    ask_at, block_at = np.triu_indices(len(levels))
    asked = honest[ask_at] - honest[block_at]
    missed = (
        data["fraud_money"]
        - stolen[ask_at]
        + costs.thief_passes * (stolen[ask_at] - stolen[block_at])
    )
    loss = costs.loss(missed, asked, honest[block_at])
    best = int(np.argmin(loss))
    return float(levels[ask_at[best]]), float(levels[block_at[best]]), float(loss[best])


def page(
    fraud: pd.Series,
    points: pd.Series,
    amount: pd.Series,
    rule: dict[str, float],
) -> str:
    html = Path(__file__).with_name("thresholds.html").read_text()
    return html.replace(MARKER, json.dumps(data(fraud, points, amount, rule)))
