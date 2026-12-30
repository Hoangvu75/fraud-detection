import numpy as np
import pandas as pd

from people import People
from settings import Settings, day_count, world_end, world_start


def payment_amounts(
    usual_amount: np.ndarray,
    category_factor: np.ndarray,
    multiplier: np.ndarray,
    rng: np.random.Generator,
    settings: Settings,
) -> np.ndarray:
    noise = rng.lognormal(0.0, settings.amount_noise_sigma, size=len(usual_amount))
    raw = usual_amount * category_factor * noise * multiplier
    rounded = np.round(raw / settings.amount_round) * settings.amount_round
    amount = np.maximum(rounded, settings.amount_minimum)
    return np.asarray(amount, dtype=np.int64)


def _hour_probability(settings: Settings) -> np.ndarray:
    weights = np.array(settings.hour_weights, dtype=np.float64)
    return np.asarray(weights / weights.sum(), dtype=np.float64)


def _places(
    settings: Settings, home: np.ndarray, rng: np.random.Generator
) -> np.ndarray:
    n_cards = len(home)
    n_days = day_count(settings)
    n_cities = len(settings.city_names)
    place = np.repeat(home[:, None], n_days, axis=1)
    busy_until = np.zeros(n_cards, dtype=np.int32)
    for day in range(n_days):
        free = busy_until <= day
        starters = np.flatnonzero(
            free & (rng.random(n_cards) < settings.trip_day_share)
        )
        if len(starters) == 0:
            continue
        length = rng.integers(
            settings.trip_days_min, settings.trip_days_max + 1, size=len(starters)
        )
        offset = rng.integers(1, n_cities, size=len(starters))
        destination = (home[starters] + offset) % n_cities
        busy_until[starters] = day + length
        for card, span, city in zip(starters, length, destination, strict=True):
            stop = min(n_days, day + int(span))
            place[int(card), day:stop] = city
    return place


def _clock(
    n: int, settings: Settings, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    hours = rng.choice(24, size=n, p=_hour_probability(settings))
    minutes = rng.integers(0, 60, size=n)
    seconds = rng.integers(0, 60, size=n)
    millis = rng.integers(0, 1000, size=n)
    return hours, minutes, seconds, millis


def _paid_us(
    day_index: np.ndarray,
    hours: np.ndarray,
    minutes: np.ndarray,
    seconds: np.ndarray,
    millis: np.ndarray,
    settings: Settings,
) -> np.ndarray:
    start_us = int(world_start(settings).value // 1000)
    day_us = 86_400_000_000
    return (
        start_us
        + day_index.astype(np.int64) * day_us
        + hours.astype(np.int64) * 3_600_000_000
        + minutes.astype(np.int64) * 60_000_000
        + seconds.astype(np.int64) * 1_000_000
        + millis.astype(np.int64) * 1000
    )


def _pools(
    people: People, settings: Settings
) -> tuple[list[np.ndarray], list[np.ndarray], np.ndarray, np.ndarray]:
    physical = []
    physical_prob = []
    for city in range(len(settings.city_names)):
        shops = np.flatnonzero(people.city_of_shop == city)
        weights = people.popularity[shops]
        physical.append(shops)
        physical_prob.append(weights / weights.sum())
    online = np.flatnonzero(people.city_of_shop < 0)
    online_weights = people.popularity[online]
    return physical, physical_prob, online, online_weights / online_weights.sum()


def _sample_physical(
    city_index: np.ndarray,
    physical: list[np.ndarray],
    physical_prob: list[np.ndarray],
    rng: np.random.Generator,
) -> np.ndarray:
    chosen = np.empty(len(city_index), dtype=np.int32)
    for city, shops in enumerate(physical):
        mask = city_index == city
        count = int(mask.sum())
        if count:
            chosen[mask] = rng.choice(shops, size=count, p=physical_prob[city])
    return chosen


def _favourite_flags(people: People) -> np.ndarray:
    flags = np.zeros((len(people.home), len(people.popularity)), dtype=bool)
    rows = np.repeat(np.arange(len(people.home)), people.favourites.shape[1])
    flags[rows, people.favourites.ravel()] = True
    return flags


def _pick_favourites(
    card_index: np.ndarray, people: People, rng: np.random.Generator
) -> np.ndarray:
    shops = people.favourites[card_index]
    weights = people.popularity[shops]
    weights = weights / weights.sum(axis=1, keepdims=True)
    draw = rng.random(len(card_index))
    pick = (draw[:, None] > np.cumsum(weights, axis=1)).sum(axis=1)
    pick = np.minimum(pick, shops.shape[1] - 1)
    chosen = shops[np.arange(len(card_index)), pick]
    return np.asarray(chosen, dtype=np.int32)


def _choose_shops(
    card_index: np.ndarray,
    city_index: np.ndarray,
    people: People,
    settings: Settings,
    rng: np.random.Generator,
    physical: list[np.ndarray],
    physical_prob: list[np.ndarray],
    online: np.ndarray,
    online_prob: np.ndarray,
    favourite_flags: np.ndarray,
) -> np.ndarray:
    n = len(card_index)
    roll = rng.random(n)
    favourite_cut = settings.favourite_share
    online_cut = settings.favourite_share + settings.online_share
    want_favourite = roll < favourite_cut
    want_online = (roll >= favourite_cut) & (roll < online_cut)
    want_other = roll >= online_cut
    at_home = city_index == people.home[card_index]

    shops = np.empty(n, dtype=np.int32)
    home_favourite = want_favourite & at_home
    if home_favourite.any():
        shops[home_favourite] = _pick_favourites(
            card_index[home_favourite], people, rng
        )
    if want_online.any():
        shops[want_online] = rng.choice(
            online, size=int(want_online.sum()), p=online_prob
        )

    # On a trip the card has no favourites in the city it is in, so those payments use any shop there.
    city_draw = (want_favourite & ~at_home) | (want_other & ~at_home)
    if city_draw.any():
        shops[city_draw] = _sample_physical(
            city_index[city_draw], physical, physical_prob, rng
        )

    other_home = want_other & at_home
    if other_home.any():
        drawn = _sample_physical(city_index[other_home], physical, physical_prob, rng)
        cards = card_index[other_home]
        retry = favourite_flags[cards, drawn]
        while retry.any():
            drawn[retry] = _sample_physical(
                city_index[other_home][retry], physical, physical_prob, rng
            )
            retry = favourite_flags[cards, drawn]
        shops[other_home] = drawn
    return shops


def make_honest(
    settings: Settings, people: People, rng: np.random.Generator
) -> pd.DataFrame:
    n_cards = settings.card_count
    n_days = day_count(settings)
    place = _places(settings, people.home, rng)
    # The gamma draw is a daily rate: a payment count has to be a whole number.
    counts = rng.poisson(people.rate[:, None], size=(n_cards, n_days)).astype(np.int32)

    shopping = rng.random((n_cards, n_days)) < settings.shopping_day_share
    extra = np.zeros((n_cards, n_days), dtype=np.int32)
    extra[shopping] = rng.integers(
        settings.shopping_extra_min,
        settings.shopping_extra_max + 1,
        size=int(shopping.sum()),
    )

    physical, physical_prob, online, online_prob = _pools(people, settings)
    favourite_flags = _favourite_flags(people)

    card_grid = np.repeat(np.arange(n_cards, dtype=np.int32), n_days)
    day_grid = np.tile(np.arange(n_days, dtype=np.int32), n_cards)
    base_card = np.repeat(card_grid, counts.ravel())
    base_day = np.repeat(day_grid, counts.ravel())
    base_city = place[base_card, base_day]
    hours, minutes, seconds, millis = _clock(len(base_card), settings, rng)
    base_shop = _choose_shops(
        base_card,
        base_city,
        people,
        settings,
        rng,
        physical,
        physical_prob,
        online,
        online_prob,
        favourite_flags,
    )
    base_us = _paid_us(base_day, hours, minutes, seconds, millis, settings)

    marked = shopping.ravel()
    shop_card = card_grid[marked]
    shop_day = day_grid[marked]
    shop_extra = extra.ravel()[marked]
    start_hours, start_minutes, start_seconds, start_millis = _clock(
        len(shop_card), settings, rng
    )
    start_us = _paid_us(
        shop_day, start_hours, start_minutes, start_seconds, start_millis, settings
    )
    extra_card = np.repeat(shop_card, shop_extra)
    extra_day = np.repeat(shop_day, shop_extra)
    window_ms = int(settings.shopping_window_hours * 3_600_000)
    offset_ms = rng.integers(0, window_ms + 1, size=len(extra_card))
    extra_us = np.repeat(start_us, shop_extra) + offset_ms.astype(np.int64) * 1000
    extra_city = place[extra_card, extra_day]
    extra_shop = _sample_physical(extra_city, physical, physical_prob, rng)

    card_index = np.concatenate([base_card, extra_card])
    shop_index = np.concatenate([base_shop, extra_shop])
    paid_us = np.concatenate([base_us, extra_us])

    end_us = int(world_end(settings).value // 1000)
    keep = paid_us < end_us
    card_index = card_index[keep]
    shop_index = shop_index[keep]
    paid_us = paid_us[keep]

    multiplier = np.ones(len(card_index), dtype=np.float64)
    big = rng.random(len(card_index)) < settings.big_purchase_share
    multiplier[big] = rng.uniform(
        settings.big_purchase_min, settings.big_purchase_max, size=int(big.sum())
    )
    amount = payment_amounts(
        people.usual_amount[card_index],
        people.factor_of_shop[shop_index],
        multiplier,
        rng,
        settings,
    )
    return pd.DataFrame(
        {
            "card_id": people.card_ids[card_index],
            "shop_id": people.shop_ids[shop_index],
            "amount": amount,
            "paid_at": pd.to_datetime(paid_us, unit="us", utc=True),
            "card_index": card_index,
            "shop_index": shop_index,
        }
    )
