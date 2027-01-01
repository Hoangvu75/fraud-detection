import random
from pathlib import Path

import pandas as pd

# Same guesses as Costs in training/thresholds.py.
HONEST_CONFIRMS = 0.95
THIEF_CONFIRMS = 0.10
REPLY_MIN_SECONDS = 5.0
REPLY_MAX_SECONDS = 40.0


def stolen_ids(folder: Path) -> set[str]:
    # Every stolen payment has a complaint, whenever it is reported, and no honest one has.
    rows = pd.read_parquet(folder / "complaints.parquet", columns=["payment_id"])
    return set(rows["payment_id"].astype(str))


def reply(payment_id: str, stolen: bool) -> tuple[float, bool]:
    rng = random.Random(payment_id)
    delay = rng.uniform(REPLY_MIN_SECONDS, REPLY_MAX_SECONDS)
    chance = THIEF_CONFIRMS if stolen else HONEST_CONFIRMS
    return delay, rng.random() < chance
