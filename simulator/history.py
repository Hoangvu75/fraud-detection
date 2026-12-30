import argparse
import sys
from dataclasses import replace
from datetime import date, datetime, time

from lake import holds_payments_from, write_world
from settings import Settings, vietnam
from world import known_at, make_world


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--until", required=True)
    args = parser.parse_args()
    until = date.fromisoformat(args.until)
    settings = Settings()
    now = datetime.combine(until, time.min, tzinfo=vietnam(settings))
    if holds_payments_from(now):
        sys.exit("The lake holds live payments too, and this would delete them")
    script = make_world(settings)
    known = known_at(script, now)
    # Live payments need their true answer too, so the truth is ahead of the payments: join the two
    write_world(replace(known, truth=script.truth))

    payments = len(known.payments)
    frauds = len(known.truth)
    share = frauds / payments if payments else 0.0
    arrived = set(known.complaints["payment_id"])
    waiting = int((~known.truth["payment_id"].isin(arrived)).sum())
    print(f"payments: {payments}")
    print(f"frauds: {frauds}")
    print(f"share: {share:.6f}")
    for kind, count in known.truth["kind"].value_counts().sort_index().items():
        print(f"{kind}: {int(count)}")
    print(f"complaints: {len(known.complaints)}")
    print(f"unreported frauds: {waiting}")


if __name__ == "__main__":
    main()
