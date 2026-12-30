from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

import pandas as pd


@dataclass(frozen=True)
class Settings:
    seed: int = 7

    start_day: date = date(2026, 9, 1)
    end_day: date = date(2027, 3, 31)  # last Vietnam day, included
    utc_offset_hours: int = 7

    card_count: int = 5000
    city_names: tuple[str, ...] = (
        "Hanoi",
        "Ho Chi Minh City",
        "Da Nang",
        "Can Tho",
    )
    city_shares: tuple[float, ...] = (0.35, 0.40, 0.15, 0.10)

    shop_count: int = 400
    online_shop_count: int = 60
    categories: tuple[str, ...] = (
        "groceries",
        "food",
        "fuel",
        "clothing",
        "electronics",
    )
    category_factors: tuple[float, ...] = (1.0, 0.6, 0.5, 2.5, 8.0)
    physical_category_shares: tuple[float, ...] = (0.35, 0.35, 0.12, 0.12, 0.06)
    online_categories: tuple[str, ...] = ("food", "clothing", "electronics")
    # The brief names these categories and gives no split, so they share the shops equally.
    online_category_shares: tuple[float, ...] = (1 / 3, 1 / 3, 1 / 3)
    shop_popularity_sigma: float = 1.0

    usual_amount_median: float = 200_000
    usual_amount_sigma: float = 0.5
    payments_per_day_mean: float = 2.0
    payments_per_day_shape: float = 2.0  # gamma shape; the scale follows from the mean
    favourite_count: int = 8
    favourite_share: float = 0.65
    online_share: float = 0.15
    other_share: float = 0.20

    amount_noise_sigma: float = 0.5
    amount_round: int = 1000
    amount_minimum: int = 5000

    # Almost nothing from 1 to 5, peaks at 12 and 19.
    hour_weights: tuple[float, ...] = (
        1.5,
        0.2,
        0.15,
        0.15,
        0.15,
        0.3,
        2.0,
        4.0,
        6.0,
        7.0,
        7.5,
        8.0,
        11.0,
        8.0,
        7.0,
        7.0,
        7.5,
        8.0,
        9.5,
        11.0,
        8.0,
        6.0,
        4.0,
        2.5,
    )

    # Honest behaviour that looks like fraud: this is what makes the problem hard.
    trip_day_share: float = 0.006
    trip_days_min: int = 2
    trip_days_max: int = 6
    shopping_day_share: float = 0.005
    shopping_extra_min: int = 4
    shopping_extra_max: int = 8
    shopping_window_hours: float = 2.0
    big_purchase_share: float = 0.004
    big_purchase_min: float = 6.0
    big_purchase_max: float = 20.0

    stolen_per_day: float = 4.0
    stolen_payments_min: int = 6
    stolen_payments_max: int = 12
    stolen_window_minutes: int = 40
    stolen_hot_weight: float = 3.0
    stolen_amount_min: float = 1.0
    stolen_amount_max: float = 3.0

    skim_every_days: int = 3
    skim_reader_days: int = 5
    skim_card_share: float = 0.25
    skim_delay_min_days: float = 1.0
    skim_delay_max_days: float = 14.0
    skim_payments_min: int = 1
    skim_payments_max: int = 3
    skim_window_hours: float = 3.0
    skim_amount_min: float = 1.0
    skim_amount_max: float = 5.0

    spike_per_day: float = 12.0
    spike_payments_min: int = 1
    spike_payments_max: int = 2
    spike_window_hours: float = 1.0
    spike_amount_min: float = 2.0
    spike_amount_max: float = 6.0

    complaint_delay_min_days: float = 3.0
    complaint_delay_span_days: float = 26.0
    complaint_beta_a: float = 1.5
    complaint_beta_b: float = 3.0


def day_count(settings: Settings) -> int:
    return (settings.end_day - settings.start_day).days + 1


def vietnam(settings: Settings) -> timezone:
    return timezone(timedelta(hours=settings.utc_offset_hours))


def world_start(settings: Settings) -> pd.Timestamp:
    start = datetime.combine(settings.start_day, time.min, tzinfo=vietnam(settings))
    return pd.Timestamp(start).tz_convert("UTC")


def world_end(settings: Settings) -> pd.Timestamp:
    # Exclusive: the morning after the last Vietnam day.
    nxt = settings.end_day + timedelta(days=1)
    end = datetime.combine(nxt, time.min, tzinfo=vietnam(settings))
    return pd.Timestamp(end).tz_convert("UTC")
