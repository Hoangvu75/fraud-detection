import sys
from pathlib import Path

from settings import Settings
from world import make_world


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("usage: script.py FOLDER")
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    world = make_world(Settings())
    world.payments.to_parquet(folder / "payments.parquet", index=False)
    complaints = world.complaints.sort_values(
        ["reported_at", "payment_id"], kind="mergesort"
    ).reset_index(drop=True)
    complaints.to_parquet(folder / "complaints.parquet", index=False)


if __name__ == "__main__":
    main()
