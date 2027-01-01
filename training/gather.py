import sys
from dataclasses import asdict
from datetime import date

from card_now import for_learning, open_store

import files
from answers import answers
from lake import Lake
from learn import FEATURES
from split import midnight, split_for


def gather(night: date) -> None:
    split = split_for(night)
    as_of = midnight(night)
    lake = Lake()
    store = open_store()
    totals: dict[str, int | float] = {}
    for name, start, end in split.periods():
        cutoff = midnight(split.exam_from) if name == "learn" else as_of
        payments = lake.payments_between(start, end)
        payments[FEATURES] = for_learning(store, payments)
        table, counts = answers(
            payments[["payment_id", "paid_at", *FEATURES]],
            lake.complaints_before(cutoff),
            lake.decisions_between(start, cutoff),
            lake.confirmations_before(cutoff),
        )
        table = table.sort_values(["paid_at", "payment_id"])
        files.write_table(night, f"{name}/payments.parquet", table)
        totals.update({f"{name}_{key}": value for key, value in counts.items()})
        print(
            f"{name} [{start.date()}, {end.date()}): "
            f"{len(table)} payments, {table['fraud'].sum()} frauds, "
            + ", ".join(f"{key}={value}" for key, value in counts.items())
        )
    files.write_json(
        night,
        "gathered.json",
        {
            "as_of": as_of.isoformat(),
            **totals,
            **{key: day.isoformat() for key, day in asdict(split).items()},
            **{
                f"{key.removeprefix('fraud.')}_snapshot": value
                for key, value in lake.snapshots().items()
            },
        },
    )


if __name__ == "__main__":
    gather(date.fromisoformat(sys.argv[1]))
