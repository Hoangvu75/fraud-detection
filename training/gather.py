import sys
from dataclasses import asdict
from datetime import date

from card_now import for_learning, open_store

import files
from lake import Lake
from learn import FEATURES
from split import midnight, split_for


def gather(night: date) -> None:
    split = split_for(night)
    as_of = midnight(night)
    lake = Lake()
    store = open_store()
    for name, start, end in split.periods():
        cutoff = midnight(split.exam_from) if name == "learn" else as_of
        payments = lake.payments_between(start, end, cutoff)
        payments[FEATURES] = for_learning(store, payments)
        table = payments[["payment_id", "paid_at", *FEATURES, "fraud"]].sort_values(
            ["paid_at", "payment_id"]
        )
        files.write_table(night, f"{name}/payments.parquet", table)
        print(
            f"{name} [{start.date()}, {end.date()}): "
            f"{len(table)} payments, {table['fraud'].sum()} frauds"
        )
    files.write_json(
        night,
        "gathered.json",
        {
            "as_of": as_of.isoformat(),
            **{key: day.isoformat() for key, day in asdict(split).items()},
            **{
                f"{key.removeprefix('fraud.')}_snapshot": value
                for key, value in lake.snapshots().items()
            },
        },
    )


if __name__ == "__main__":
    gather(date.fromisoformat(sys.argv[1]))
