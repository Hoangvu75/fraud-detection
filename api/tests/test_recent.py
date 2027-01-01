import time
from datetime import UTC, datetime, timedelta

from recent import Recent


def decision(
    payment_id: str,
    answer: str,
    at: datetime,
    amount: int = 10_000,
    decided_by: str = "model",
    payments_now: int | None = 2,
    points: float | None = 0.01,
) -> dict[str, object]:
    utc = at.astimezone(UTC)
    stamp = utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"
    return {
        "payment_id": payment_id,
        "card_id": "c1",
        "decided_at": stamp,
        "answer": answer,
        "decided_by": decided_by,
        "why_rule": None if decided_by == "model" else "store",
        "payments_now": payments_now,
        "amount_now": amount,
        "amount": amount,
        "points": points,
        "model_version": "1",
        "ask_above": 0.02,
        "block_above": 0.27,
        "total_ms": 12,
        "times_usual": None,
        "known_shop": 0,
    }


def confirmation(payment_id: str, confirmed: bool, at: datetime) -> dict[str, object]:
    utc = at.astimezone(UTC)
    stamp = utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"
    return {
        "payment_id": payment_id,
        "card_id": "c1",
        "confirmed": confirmed,
        "answered_at": stamp,
    }


def test_asked_instead_uses_the_recorded_limit() -> None:
    recent = Recent()
    now = datetime.now(UTC)
    recent.decision(decision("p1", "ask", now, points=0.28))
    recent.decision(decision("p2", "ask", now, points=0.27))
    recent.decision(decision("p3", "block", now, points=0.28))
    recent.decision(decision("p4", "ask", now, decided_by="rule", points=None))
    summary = recent.summary(now)
    for rows in (summary["last"], summary["asked_or_blocked"]):
        assert [row["asked_instead"] for row in rows] == [True, False, False, False]
    assert summary["totals"]["ask"] == 3


def test_confirmation_before_decision() -> None:
    recent = Recent()
    now = datetime.now(UTC)
    recent.confirmation(confirmation("p1", True, now))
    recent.decision(decision("p1", "ask", now))
    summary = recent.summary(now)
    assert summary["last"][0]["reply"] == "yes"
    assert summary["totals"]["confirmed"] == 1
    assert summary["totals"]["waiting"] == 0


def test_five_minutes_without_a_reply() -> None:
    recent = Recent()
    asked = datetime.now(UTC)
    recent.decision(decision("p1", "ask", asked, amount=50_000))
    early = recent.summary(asked + timedelta(minutes=4, seconds=59))
    assert early["last"][0]["reply"] == "waiting"
    assert early["totals"]["waiting"] == 1
    assert early["totals"]["not_confirmed"] == 0
    late = recent.summary(asked + timedelta(minutes=5))
    assert late["last"][0]["reply"] == "no"
    assert late["totals"]["waiting"] == 0
    assert late["totals"]["not_confirmed"] == 1
    assert late["totals"]["amount_not_confirmed"] == 50_000


def test_older_than_a_day_is_dropped() -> None:
    recent = Recent()
    now = datetime.now(UTC)
    recent.decision(decision("old", "pass", now - timedelta(hours=24, seconds=1)))
    recent.decision(decision("kept", "block", now - timedelta(hours=23), amount=9_000))
    recent.confirmation(confirmation("gone", False, now - timedelta(hours=25)))
    summary = recent.summary(now)
    assert summary["totals"]["payments"] == 1
    assert summary["last"][0]["answer"] == "block"
    assert summary["totals"]["amount_block"] == 9_000


def test_totals() -> None:
    recent = Recent()
    now = datetime.now(UTC)
    recent.decision(decision("p1", "pass", now - timedelta(minutes=10), amount=1_000))
    recent.decision(decision("p2", "ask", now - timedelta(minutes=10), amount=2_000))
    recent.confirmation(confirmation("p2", True, now - timedelta(minutes=9)))
    recent.decision(decision("p3", "ask", now - timedelta(minutes=10), amount=3_000))
    recent.confirmation(confirmation("p3", False, now - timedelta(minutes=9)))
    recent.decision(decision("p4", "ask", now - timedelta(minutes=1), amount=4_000))
    recent.decision(
        decision(
            "p5",
            "block",
            now - timedelta(minutes=2),
            amount=5_000,
            decided_by="rule",
            points=None,
        )
    )
    recent.decision(
        decision(
            "p6",
            "ask",
            now - timedelta(minutes=6),
            amount=6_000,
            decided_by="rule",
            points=None,
        )
    )
    summary = recent.summary(now)
    assert summary["totals"] == {
        "payments": 6,
        "pass": 1,
        "ask": 4,
        "block": 1,
        "confirmed": 1,
        "not_confirmed": 2,
        "waiting": 1,
        "by_rule": 2,
        "amount_block": 5_000,
        "amount_not_confirmed": 9_000,
    }
    assert [row["reply"] for row in summary["last"]] == [
        "waiting",
        None,
        "no",
        None,
        "yes",
        "no",
    ]
    assert summary["last"][0]["at"].endswith("Z")
    assert len(summary["last"]) == 6
    unusual = summary["asked_or_blocked"]
    assert unusual == [row for row in summary["last"] if row["answer"] != "pass"]


def test_twenty_thousand_decisions_then_summary() -> None:
    recent = Recent()
    now = datetime.now(UTC)
    started = time.perf_counter()
    for index in range(20_000):
        recent.decision(decision(f"p{index}", "pass", now))
    summary = recent.summary(now)
    elapsed = time.perf_counter() - started
    assert elapsed < 2
    assert summary["totals"]["payments"] == 20_000
    assert len(summary["last"]) == 30


def test_old_decision_without_habits_still_shows() -> None:
    recent = Recent()
    now = datetime.now(UTC)
    row = decision("p1", "pass", now)
    del row["times_usual"]
    del row["known_shop"]
    recent.decision(row)
    last = recent.summary(now)["last"][0]
    assert last["times_usual"] is None
    assert last["known_shop"] is None


def test_live_row_keeps_the_habit_numbers() -> None:
    recent = Recent()
    now = datetime.now(UTC)
    row = decision("p1", "ask", now)
    row["times_usual"] = 2.4
    row["known_shop"] = 1
    recent.decision(row)
    last = recent.summary(now)["last"][0]
    assert last["times_usual"] == 2.4
    assert last["known_shop"] == 1
