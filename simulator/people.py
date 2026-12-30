from dataclasses import dataclass

import numpy as np
import pandas as pd

from settings import Settings


@dataclass(frozen=True)
class People:
    cards: pd.DataFrame
    shops: pd.DataFrame
    home: np.ndarray
    usual_amount: np.ndarray
    rate: np.ndarray
    favourites: np.ndarray
    popularity: np.ndarray
    city_of_shop: np.ndarray
    category_of_shop: np.ndarray
    factor_of_shop: np.ndarray
    card_ids: np.ndarray
    shop_ids: np.ndarray


def allocate(shares: tuple[float, ...], total: int) -> list[int]:
    raw = [share * total for share in shares]
    counts = [int(value) for value in raw]
    leftover = total - sum(counts)
    order = sorted(range(len(shares)), key=lambda i: raw[i] - counts[i], reverse=True)
    for index in order[:leftover]:
        counts[index] += 1
    return counts


def make_people(settings: Settings, rng: np.random.Generator) -> People:
    city_counts = allocate(settings.city_shares, settings.card_count)
    homes = np.concatenate(
        [np.full(count, city, dtype=np.int32) for city, count in enumerate(city_counts)]
    )
    rng.shuffle(homes)

    physical_count = settings.shop_count - settings.online_shop_count
    shop_city_counts = allocate(settings.city_shares, physical_count)
    physical_cities = np.concatenate(
        [
            np.full(count, city, dtype=np.int32)
            for city, count in enumerate(shop_city_counts)
        ]
    )
    physical_categories = np.concatenate(
        [
            np.full(count, category, dtype=np.int32)
            for category, count in enumerate(
                allocate(settings.physical_category_shares, physical_count)
            )
        ]
    )
    rng.shuffle(physical_cities)
    rng.shuffle(physical_categories)

    online_index = {
        name: settings.categories.index(name) for name in settings.online_categories
    }
    online_categories = np.concatenate(
        [
            np.full(count, online_index[name], dtype=np.int32)
            for name, count in zip(
                settings.online_categories,
                allocate(settings.online_category_shares, settings.online_shop_count),
                strict=True,
            )
        ]
    )
    rng.shuffle(online_categories)

    city_of_shop = np.concatenate(
        [np.full(settings.online_shop_count, -1, dtype=np.int32), physical_cities]
    )
    category_of_shop = np.concatenate([online_categories, physical_categories])
    order = rng.permutation(settings.shop_count)
    city_of_shop = city_of_shop[order]
    category_of_shop = category_of_shop[order]

    popularity = rng.lognormal(
        0.0, settings.shop_popularity_sigma, size=settings.shop_count
    )
    factor_of_shop = np.array(settings.category_factors, dtype=np.float64)[
        category_of_shop
    ]

    usual_amount = settings.usual_amount_median * rng.lognormal(
        0.0, settings.usual_amount_sigma, size=settings.card_count
    )
    scale = settings.payments_per_day_mean / settings.payments_per_day_shape
    rate = rng.gamma(settings.payments_per_day_shape, scale, size=settings.card_count)

    physical_by_city = [
        np.flatnonzero(city_of_shop == city) for city in range(len(settings.city_names))
    ]
    for city, city_shops in enumerate(physical_by_city):
        if len(city_shops) < settings.favourite_count:
            raise ValueError(
                f"{settings.city_names[city]} has fewer shops than favourites"
            )
        if len(city_shops) < settings.stolen_payments_max:
            raise ValueError(
                f"{settings.city_names[city]} has too few shops for a stolen card"
            )

    favourites = np.empty(
        (settings.card_count, settings.favourite_count), dtype=np.int32
    )
    for card in range(settings.card_count):
        city_shops = physical_by_city[int(homes[card])]
        weights = popularity[city_shops]
        weights = weights / weights.sum()
        favourites[card] = rng.choice(
            city_shops, size=settings.favourite_count, replace=False, p=weights
        )

    card_ids = np.array(
        [f"c{index:05d}" for index in range(1, settings.card_count + 1)]
    )
    shop_ids = np.array(
        [f"s{index:03d}" for index in range(1, settings.shop_count + 1)]
    )
    city_names = np.array(settings.city_names)
    category_names = np.array(settings.categories)
    shop_cities = np.where(
        city_of_shop < 0, "online", city_names[np.maximum(city_of_shop, 0)]
    )

    cards = pd.DataFrame({"card_id": card_ids, "home_city": city_names[homes]})
    shops = pd.DataFrame(
        {
            "shop_id": shop_ids,
            "city": shop_cities,
            "category": category_names[category_of_shop],
        }
    )
    return People(
        cards=cards,
        shops=shops,
        home=homes,
        usual_amount=usual_amount,
        rate=rate,
        favourites=favourites,
        popularity=popularity,
        city_of_shop=city_of_shop,
        category_of_shop=category_of_shop,
        factor_of_shop=factor_of_shop,
        card_ids=card_ids,
        shop_ids=shop_ids,
    )
