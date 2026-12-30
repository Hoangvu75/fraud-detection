import argparse
from datetime import date, datetime, time

from lake import write_world
from settings import Settings, vietnam
from world import known_at, make_world


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--until", required=True)
    args = parser.parse_args()
    until = date.fromisoformat(args.until)
    settings = Settings()
    now = datetime.combine(until, time.min, tzinfo=vietnam(settings))
    world = known_at(make_world(settings), now)
    write_world(world)

    payments = len(world.payments)
    frauds = len(world.truth)
    share = frauds / payments if payments else 0.0
    arrived = set(world.complaints["payment_id"])
    waiting = int((~world.truth["payment_id"].isin(arrived)).sum())
    print(f"payments: {payments}")
    print(f"frauds: {frauds}")
    print(f"share: {share:.6f}")
    for kind, count in world.truth["kind"].value_counts().sort_index().items():
        print(f"{kind}: {int(count)}")
    print(f"complaints: {len(world.complaints)}")
    print(f"unreported frauds: {waiting}")


if __name__ == "__main__":
    main()
