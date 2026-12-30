from dataclasses import dataclass
from datetime import datetime

import numpy as np
import pandas as pd

from fraud import make_skimmed, make_spike, make_stolen
from honest import make_honest
from people import make_people
from settings import Settings


@dataclass(frozen=True)
class World:
    cards: pd.DataFrame
    shops: pd.DataFrame
    payments: pd.DataFrame
    complaints: pd.DataFrame
    truth: pd.DataFrame


def _generators(seed: int) -> tuple[np.random.Generator, ...]:
    spawned = np.random.SeedSequence(seed).spawn(7)
    return tuple(np.random.default_rng(item) for item in spawned)


def _mix(
    honest: pd.DataFrame, fraud: pd.DataFrame, rng: np.random.Generator
) -> tuple[pd.DataFrame, pd.DataFrame]:
    honest_rows = honest.loc[:, ["card_id", "shop_id", "amount", "paid_at"]].copy()
    fraud_rows = fraud.loc[:, ["card_id", "shop_id", "amount", "paid_at"]].copy()
    payments = pd.concat([honest_rows, fraud_rows], ignore_index=True)
    kind = np.concatenate(
        [
            np.full(len(honest_rows), "", dtype=object),
            fraud["kind"].to_numpy(),
        ]
    )
    misuse = np.concatenate(
        [
            np.full(len(honest_rows), -1, dtype=np.int64),
            fraud["misuse"].to_numpy(dtype=np.int64),
        ]
    )
    paid = payments["paid_at"].astype("int64").to_numpy()
    tie = rng.random(len(payments))
    order = np.lexsort((tie, paid))
    payments = payments.iloc[order].reset_index(drop=True)
    kind = kind[order]
    misuse = misuse[order]
    payments.insert(
        0, "payment_id", [f"p{index:07d}" for index in range(1, len(payments) + 1)]
    )
    fraud_mask = kind != ""
    truth = pd.DataFrame(
        {
            "payment_id": payments.loc[fraud_mask, "payment_id"].to_numpy(),
            "kind": kind[fraud_mask],
            "misuse": misuse[fraud_mask],
        }
    )
    return payments, truth


def _complaints(
    payments: pd.DataFrame,
    truth: pd.DataFrame,
    settings: Settings,
    rng: np.random.Generator,
) -> pd.DataFrame:
    if truth.empty:
        return pd.DataFrame(
            {
                "payment_id": pd.Series(dtype="object"),
                "reported_at": pd.Series(dtype="datetime64[us, UTC]"),
            }
        )
    joined = truth.merge(payments.loc[:, ["payment_id", "paid_at"]], on="payment_id")
    rows: list[dict[str, object]] = []
    for _, group in joined.groupby("misuse", sort=True):
        last = group["paid_at"].max()
        delay = (
            settings.complaint_delay_min_days
            + settings.complaint_delay_span_days
            * float(rng.beta(settings.complaint_beta_a, settings.complaint_beta_b))
        )
        reported = (last + pd.to_timedelta(delay, unit="D")).floor("us")
        for payment_id in group["payment_id"]:
            rows.append({"payment_id": payment_id, "reported_at": reported})
    complaints = pd.DataFrame(rows)
    complaints["reported_at"] = complaints["reported_at"].astype("datetime64[us, UTC]")
    return complaints.sort_values("payment_id", kind="mergesort").reset_index(drop=True)


def make_world(settings: Settings) -> World:
    people_rng, honest_rng, stolen_rng, skim_rng, spike_rng, complaint_rng, mix_rng = (
        _generators(settings.seed)
    )
    people = make_people(settings, people_rng)
    honest = make_honest(settings, people, honest_rng)
    stolen, next_misuse = make_stolen(settings, people, stolen_rng, 0)
    skimmed, next_misuse = make_skimmed(settings, people, honest, skim_rng, next_misuse)
    spike, _ = make_spike(settings, people, spike_rng, next_misuse)
    fraud = pd.concat([stolen, skimmed, spike], ignore_index=True)
    payments, truth = _mix(honest, fraud, mix_rng)
    complaints = _complaints(payments, truth, settings, complaint_rng)
    truth = (
        truth.loc[:, ["payment_id", "kind"]]
        .sort_values("payment_id", kind="mergesort")
        .reset_index(drop=True)
    )
    payments = payments.loc[
        :, ["payment_id", "card_id", "shop_id", "amount", "paid_at"]
    ]
    payments["amount"] = payments["amount"].astype("int64")
    return World(
        cards=people.cards,
        shops=people.shops,
        payments=payments,
        complaints=complaints,
        truth=truth,
    )


def known_at(world: World, now: datetime) -> World:
    moment = pd.Timestamp(now)
    if moment.tzinfo is None:
        raise ValueError("now must include a time zone")
    moment = moment.tz_convert("UTC")
    payments = world.payments.loc[world.payments["paid_at"] < moment].reset_index(
        drop=True
    )
    complaints = world.complaints.loc[
        world.complaints["reported_at"] < moment
    ].reset_index(drop=True)
    left = set(payments["payment_id"])
    truth = world.truth.loc[world.truth["payment_id"].isin(left)].reset_index(drop=True)
    return World(
        cards=world.cards,
        shops=world.shops,
        payments=payments,
        complaints=complaints,
        truth=truth,
    )
