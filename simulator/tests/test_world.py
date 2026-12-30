from datetime import date, datetime

import pandas as pd
import pytest

from settings import Settings, vietnam, world_end
from world import World, known_at, make_world


def small(seed: int = 7, stolen_per_day: float = 4.0) -> Settings:
    return Settings(
        seed=seed,
        card_count=400,
        end_day=date(2026, 10, 30),
        stolen_per_day=stolen_per_day,
    )


@pytest.fixture(scope="module")
def world() -> World:
    return make_world(small())


def honest_rows(world_payments: pd.DataFrame, truth: pd.DataFrame) -> pd.DataFrame:
    fraud_ids = set(truth["payment_id"])
    rows = world_payments.loc[~world_payments["payment_id"].isin(fraud_ids)]
    return rows.loc[:, ["card_id", "shop_id", "amount", "paid_at"]].reset_index(
        drop=True
    )


def test_same_seed_same_tables(world: World) -> None:
    again = make_world(small())
    pd.testing.assert_frame_equal(world.cards, again.cards)
    pd.testing.assert_frame_equal(world.shops, again.shops)
    pd.testing.assert_frame_equal(world.payments, again.payments)
    pd.testing.assert_frame_equal(world.complaints, again.complaints)
    pd.testing.assert_frame_equal(world.truth, again.truth)


def test_another_seed_changes_the_world(world: World) -> None:
    other = make_world(small(seed=2))
    assert not world.payments.equals(other.payments)


def test_honest_payments_ignore_stolen_count(world: World) -> None:
    changed = make_world(small(stolen_per_day=12.0))
    left = honest_rows(world.payments, world.truth).sort_values(
        ["paid_at", "card_id", "shop_id", "amount"]
    )
    right = honest_rows(changed.payments, changed.truth).sort_values(
        ["paid_at", "card_id", "shop_id", "amount"]
    )
    pd.testing.assert_frame_equal(
        left.reset_index(drop=True), right.reset_index(drop=True)
    )


def test_payment_ids_follow_time(world: World) -> None:
    payments = world.payments
    assert payments["payment_id"].is_unique
    assert payments["paid_at"].is_monotonic_increasing
    numbers = payments["payment_id"].str.slice(1).astype(int)
    assert numbers.is_monotonic_increasing


def test_complaints_cover_fraud_only(world: World) -> None:
    joined = world.complaints.merge(
        world.payments.loc[:, ["payment_id", "paid_at"]], on="payment_id"
    )
    delay = joined["reported_at"] - joined["paid_at"]
    assert (delay >= pd.Timedelta(days=3)).all()
    assert (delay <= pd.Timedelta(days=30)).all()
    fraud_ids = set(world.truth["payment_id"])
    complaint_ids = list(world.complaints["payment_id"])
    assert len(complaint_ids) == len(set(complaint_ids))
    assert set(complaint_ids) == fraud_ids
    honest_ids = set(world.payments["payment_id"]) - fraud_ids
    assert honest_ids.isdisjoint(complaint_ids)


def test_known_at_cuts_the_future(world: World) -> None:
    settings = small()
    now = datetime(2026, 10, 1, tzinfo=vietnam(settings))
    cut = known_at(world, now)
    moment = pd.Timestamp(now).tz_convert("UTC")
    assert (cut.payments["paid_at"] < moment).all()
    assert (cut.complaints["reported_at"] < moment).all()
    left = set(cut.payments["payment_id"])
    assert set(cut.truth["payment_id"]) <= left
    fraud_left = left & set(world.truth["payment_id"])
    assert set(cut.truth["payment_id"]) == fraud_left


def test_stolen_burst_stays_within_forty_minutes(world: World) -> None:
    settings = small()
    # A burst that starts in the last 40 minutes can lose payments past the end.
    safe = world_end(settings) - pd.Timedelta(minutes=settings.stolen_window_minutes)
    stolen_ids = set(world.truth.loc[world.truth["kind"] == "stolen", "payment_id"])
    stolen = world.payments.loc[world.payments["payment_id"].isin(stolen_ids)].merge(
        world.complaints, on="payment_id"
    )
    window = pd.Timedelta(minutes=40)
    checked = 0
    for _, group in stolen.groupby(["card_id", "reported_at"]):
        if group["paid_at"].max() >= safe:
            continue
        checked += 1
        assert len(group) >= 6
        assert group["paid_at"].max() - group["paid_at"].min() <= window
    assert checked > 0


def test_shopping_day_extras_stay_within_two_hours() -> None:
    settings = Settings(
        seed=7,
        card_count=400,
        end_day=date(2026, 10, 30),
        shopping_day_share=0.2,
        payments_per_day_mean=0.01,
    )
    built = make_world(settings)
    fraud_ids = set(built.truth["payment_id"])
    honest = built.payments.loc[~built.payments["payment_id"].isin(fraud_ids)].copy()
    local = honest["paid_at"].dt.tz_convert(vietnam(settings))
    honest["day"] = local.dt.date
    honest["hour"] = local.dt.hour
    window = pd.Timedelta(hours=settings.shopping_window_hours)
    shopping_days = 0
    for _, group in honest.groupby(["card_id", "day"]):
        # A burst that starts late spills past midnight, so that day is not one shopping group.
        if group["hour"].min() < 2 or group["hour"].max() >= 22:
            continue
        if len(group) < settings.shopping_extra_min:
            continue
        shopping_days += 1
        times = group["paid_at"].sort_values().tolist()
        # Ordinary payments are rare, so the extras are the payments that share two hours.
        best_left = 0
        best_right = 0
        left = 0
        for right, moment in enumerate(times):
            while times[left] < moment - window:
                left += 1
            if right - left > best_right - best_left:
                best_left = left
                best_right = right
        extras = times[best_left : best_right + 1]
        assert len(extras) >= settings.shopping_extra_min
        assert extras[-1] - extras[0] <= window
        assert len(times) - len(extras) <= 1
    assert shopping_days > 0


def test_amounts_are_thousands(world: World) -> None:
    fraud_ids = set(world.truth["payment_id"])
    honest = world.payments.loc[~world.payments["payment_id"].isin(fraud_ids), "amount"]
    fraud = world.payments.loc[world.payments["payment_id"].isin(fraud_ids), "amount"]
    assert (honest % 1000 == 0).all()
    assert (fraud % 1000 == 0).all()
    assert (honest >= 5000).all()
    assert (fraud >= 5000).all()
