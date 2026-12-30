from collections.abc import Iterator
from dataclasses import dataclass

import numpy as np
import pandas as pd

from honest import payment_amounts
from people import People
from settings import Settings, day_count, world_end, world_start

DAY_US = 86_400_000_000


@dataclass(frozen=True)
class Misuse:
    card: int
    shops: np.ndarray
    times: np.ndarray


def _empty() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "card_id": pd.Series(dtype="object"),
            "shop_id": pd.Series(dtype="object"),
            "amount": pd.Series(dtype="int64"),
            "paid_at": pd.Series(dtype="datetime64[us, UTC]"),
            "kind": pd.Series(dtype="object"),
            "misuse": pd.Series(dtype="int64"),
        }
    )


def _pick(
    rng: np.random.Generator,
    shops: np.ndarray,
    weights: np.ndarray,
    size: int,
    replace: bool,
) -> np.ndarray:
    probability = weights / weights.sum()
    return np.asarray(rng.choice(shops, size=size, replace=replace, p=probability))


def _spread(
    rng: np.random.Generator, begin: int, count: int, window_ms: int
) -> np.ndarray:
    return begin + rng.integers(0, window_ms + 1, size=count) * 1000


def _table(
    misuses: Iterator[Misuse],
    kind: str,
    factors: tuple[float, float],
    people: People,
    rng: np.random.Generator,
    settings: Settings,
    misuse_start: int,
) -> tuple[pd.DataFrame, int]:
    cards: list[np.ndarray] = []
    shops: list[np.ndarray] = []
    times: list[np.ndarray] = []
    numbers: list[np.ndarray] = []
    misuse = misuse_start
    for item in misuses:
        count = len(item.times)
        cards.append(np.full(count, item.card, dtype=np.int32))
        shops.append(np.asarray(item.shops, dtype=np.int32))
        times.append(np.asarray(item.times, dtype=np.int64))
        numbers.append(np.full(count, misuse, dtype=np.int64))
        misuse += 1
    if not cards:
        return _empty(), misuse
    card_index = np.concatenate(cards)
    shop_index = np.concatenate(shops)
    paid_us = np.concatenate(times)
    misuse_of = np.concatenate(numbers)
    # Amounts are drawn for every generated payment, including those after the end.
    multiplier = rng.uniform(factors[0], factors[1], size=len(card_index))
    amount = payment_amounts(
        people.usual_amount[card_index],
        people.factor_of_shop[shop_index],
        multiplier,
        rng,
        settings,
    )
    keep = paid_us < int(world_end(settings).value // 1000)
    if not bool(keep.any()):
        return _empty(), misuse
    return (
        pd.DataFrame(
            {
                "card_id": people.card_ids[card_index[keep]],
                "shop_id": people.shop_ids[shop_index[keep]],
                "amount": amount[keep],
                "paid_at": pd.to_datetime(paid_us[keep], unit="us", utc=True),
                "kind": kind,
                "misuse": misuse_of[keep],
            }
        ),
        misuse,
    )


def _stolen(
    settings: Settings, people: People, rng: np.random.Generator
) -> Iterator[Misuse]:
    start_us = int(world_start(settings).value // 1000)
    hot = np.array(
        [
            settings.categories.index("clothing"),
            settings.categories.index("electronics"),
        ]
    )
    by_city = [
        np.flatnonzero(people.city_of_shop == city)
        for city in range(len(settings.city_names))
    ]
    window_ms = settings.stolen_window_minutes * 60 * 1000
    for day in range(day_count(settings)):
        day_us = start_us + day * DAY_US
        for _ in range(int(rng.poisson(settings.stolen_per_day))):
            card = int(rng.integers(0, settings.card_count))
            count = int(
                rng.integers(
                    settings.stolen_payments_min, settings.stolen_payments_max + 1
                )
            )
            city_shops = by_city[int(people.home[card])]
            weights = people.popularity[city_shops].copy()
            weights[np.isin(people.category_of_shop[city_shops], hot)] *= (
                settings.stolen_hot_weight
            )
            shops = _pick(rng, city_shops, weights, count, replace=False)
            begin = day_us + int(rng.integers(0, 86_400_000)) * 1000
            yield Misuse(card, shops, _spread(rng, begin, count, window_ms))


def _skimmed(
    settings: Settings, people: People, honest: pd.DataFrame, rng: np.random.Generator
) -> Iterator[Misuse]:
    start = world_start(settings)
    physical = np.flatnonzero(people.city_of_shop >= 0)
    shop_paid = honest["shop_index"].to_numpy()
    card_paid = honest["card_index"].to_numpy()
    paid_honest = (
        honest["paid_at"]
        .dt.tz_convert("UTC")
        .astype("datetime64[ns, UTC]")
        .astype("int64")
        .to_numpy()
        // 1000
    )
    window_ms = int(settings.skim_window_hours * 3_600_000)
    for day in range(0, day_count(settings), settings.skim_every_days):
        shop = int(
            _pick(rng, physical, people.popularity[physical], 1, replace=True)[0]
        )
        opened = start + pd.Timedelta(days=day)
        closed = opened + pd.Timedelta(days=settings.skim_reader_days)
        start_us = int(opened.tz_convert("UTC").value // 1000)
        stop_us = int(closed.tz_convert("UTC").value // 1000)
        at_shop = (
            (shop_paid == shop) & (paid_honest >= start_us) & (paid_honest < stop_us)
        )
        if not bool(at_shop.any()):
            continue
        # The card is copied on the first payment under the reader.
        first = (
            pd.DataFrame({"card": card_paid[at_shop], "paid": paid_honest[at_shop]})
            .groupby("card", sort=True)["paid"]
            .min()
        )
        victims = first.index.to_numpy()
        copied = first.to_numpy()
        chosen = rng.random(len(victims)) < settings.skim_card_share
        for victim, copied_at in zip(victims[chosen], copied[chosen], strict=True):
            card = int(victim)
            delay = float(
                rng.uniform(settings.skim_delay_min_days, settings.skim_delay_max_days)
            )
            begin = int(copied_at + delay * DAY_US)
            begin -= begin % 1000
            count = int(
                rng.integers(settings.skim_payments_min, settings.skim_payments_max + 1)
            )
            home = int(people.home[card])
            away = np.flatnonzero(
                (people.city_of_shop < 0) | (people.city_of_shop != home)
            )
            shops = _pick(rng, away, people.popularity[away], count, replace=True)
            yield Misuse(card, shops, _spread(rng, begin, count, window_ms))


def _spike(
    settings: Settings, people: People, rng: np.random.Generator
) -> Iterator[Misuse]:
    start_us = int(world_start(settings).value // 1000)
    electronics = settings.categories.index("electronics")
    window_ms = int(settings.spike_window_hours * 3_600_000)
    for day in range(day_count(settings)):
        day_us = start_us + day * DAY_US
        for _ in range(int(rng.poisson(settings.spike_per_day))):
            card = int(rng.integers(0, settings.card_count))
            count = int(
                rng.integers(
                    settings.spike_payments_min, settings.spike_payments_max + 1
                )
            )
            home = int(people.home[card])
            pool = np.flatnonzero(
                (people.category_of_shop == electronics)
                & ((people.city_of_shop < 0) | (people.city_of_shop == home))
            )
            shops = _pick(rng, pool, people.popularity[pool], count, replace=True)
            begin = day_us + int(rng.integers(0, 86_400_000)) * 1000
            yield Misuse(card, shops, _spread(rng, begin, count, window_ms))


def make_stolen(
    settings: Settings, people: People, rng: np.random.Generator, misuse_start: int
) -> tuple[pd.DataFrame, int]:
    return _table(
        _stolen(settings, people, rng),
        "stolen",
        (settings.stolen_amount_min, settings.stolen_amount_max),
        people,
        rng,
        settings,
        misuse_start,
    )


def make_skimmed(
    settings: Settings,
    people: People,
    honest: pd.DataFrame,
    rng: np.random.Generator,
    misuse_start: int,
) -> tuple[pd.DataFrame, int]:
    return _table(
        _skimmed(settings, people, honest, rng),
        "skimmed",
        (settings.skim_amount_min, settings.skim_amount_max),
        people,
        rng,
        settings,
        misuse_start,
    )


def make_spike(
    settings: Settings, people: People, rng: np.random.Generator, misuse_start: int
) -> tuple[pd.DataFrame, int]:
    return _table(
        _spike(settings, people, rng),
        "spike",
        (settings.spike_amount_min, settings.spike_amount_max),
        people,
        rng,
        settings,
        misuse_start,
    )
