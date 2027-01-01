import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import create_app, read_settings
from decide import Limits, Rule
from events import Events
from recent import Recent

RULE = Rule(2_000_000, 4)
CONTRACT = {
    "payment_id",
    "card_id",
    "decided_at",
    "answer",
    "decided_by",
    "why_rule",
    "payments_now",
    "amount_now",
    "amount",
    "points",
    "model_version",
    "ask_above",
    "block_above",
    "total_ms",
    "ask_one_in",
    "times_usual",
    "known_shop",
}


class Online:
    def __init__(self, row: dict[str, list[Any]]) -> None:
        self.row = row

    def to_dict(self, include_event_timestamps: bool = False) -> dict[str, list[Any]]:
        return self.row


def fresh_row(
    payments: int = 2,
    amount: int = 300_000,
    payments_30d: int | None = None,
    amount_30d: int | None = None,
    shops_30d: list[str] | None = None,
    habits_seen: int | None = None,
) -> dict[str, list[Any]]:
    seen = int((datetime.now(UTC) - timedelta(minutes=5)).timestamp())
    return {
        "payments_1h": [payments],
        "amount_1h": [amount],
        "payments_1h__ts": [seen],
        "amount_1h__ts": [seen],
        "payments_30d": [payments_30d],
        "amount_30d": [amount_30d],
        "shops_30d": [shops_30d],
        "payments_30d__ts": [habits_seen],
        "amount_30d__ts": [habits_seen],
        "shops_30d__ts": [habits_seen],
    }


class Store:
    def __init__(
        self,
        row: dict[str, list[Any]] | None = None,
        error: Exception | None = None,
        delay: float = 0,
    ) -> None:
        self.row = row if row is not None else fresh_row()
        self.error = error
        self.delay = delay
        self.calls = 0

    def get_online_features(
        self, features: list[str], entity_rows: list[dict[str, str]]
    ) -> Online:
        self.calls += 1
        # Warmup is the first call; only the request under test is late.
        if self.delay and self.calls > 1:
            time.sleep(self.delay)
        if self.error and self.calls > 1:
            raise self.error
        return Online(self.row)


class Model:
    def __init__(
        self, points: object = 0.01, error: Exception | None = None, delay: float = 0
    ) -> None:
        self.points = points
        self.error = error
        self.delay = delay
        self.calls = 0
        self.seen: list[dict[str, Any]] = []

    def __call__(self, figures: dict[str, Any]) -> object:
        self.calls += 1
        self.seen.append(figures)
        if self.delay and self.calls > 1:
            time.sleep(self.delay)
        if self.error and self.calls > 1:
            raise self.error
        if self.calls > 1:
            return self.points
        return 0.01


class Quiet:
    def payment(self, *args: object) -> None:
        return None

    def decision(self, *args: object) -> None:
        return None

    def confirmation(self, *args: object) -> None:
        return None

    def close(self) -> None:
        return None


class Capture:
    def __init__(self) -> None:
        self.sent: list[tuple[str, bytes, bytes]] = []

    def produce(
        self,
        topic: str,
        key: bytes | None = None,
        value: bytes | None = None,
        on_delivery: object = None,
    ) -> None:
        assert key is not None and value is not None
        self.sent.append((topic, key, value))

    def poll(self, timeout: float = 0) -> int:
        return 0

    def flush(self, timeout: float = 0) -> int:
        return 0


class Boom:
    def produce(self, *args: object, **kwargs: object) -> None:
        raise RuntimeError("down")

    def poll(self, timeout: float = 0) -> int:
        return 0

    def flush(self, timeout: float = 0) -> int:
        return 0


def paid(
    amount: int = 60_000,
    card_id: str = "c01901",
    payment_id: str = "p1",
    shop_id: str = "s1",
    paid_at: str | None = None,
) -> dict[str, object]:
    return {
        "payment_id": payment_id,
        "card_id": card_id,
        "shop_id": shop_id,
        "amount": amount,
        "paid_at": paid_at or datetime.now(UTC).isoformat(),
    }


def client(
    store: Store,
    model: Model,
    events: Any = None,
    recent: Recent | None = None,
    ask_one_in: int = 20,
) -> TestClient:
    return TestClient(
        create_app(
            store=store,
            model=model,
            events=Quiet() if events is None else events,
            recent=Recent() if recent is None else recent,
            endpoint="fraud",
            version="1",
            limits=Limits(0.02, 0.27, ask_one_in),
            rule=RULE,
        )
    )


def test_ask_one_in_setting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASK_ONE_IN", "7")
    assert read_settings()[2].ask_one_in == 7
    monkeypatch.setenv("ASK_ONE_IN", "-1")
    with pytest.raises(ValueError, match="ASK_ONE_IN"):
        read_settings()


@pytest.mark.parametrize(
    ("payment_id", "points", "rate", "answer", "instead", "recorded"),
    [
        ("p3", 0.9, 20, "ask", True, 20),
        ("p1", 0.9, 20, "block", False, 20),
        ("p3", 0.27, 20, "ask", False, 20),
        ("p3", 0.9, 0, "block", False, None),
        ("p1", 0.9, 1, "ask", True, 1),
        ("p3", None, 20, "ask", False, None),
    ],
)
def test_ask_instead_of_block(
    payment_id: str,
    points: float | None,
    rate: int,
    answer: str,
    instead: bool,
    recorded: int | None,
) -> None:
    capture = Capture()
    payment = paid(payment_id=payment_id, amount=3_000_000)
    with (
        client(Store(), Model(points), Events(capture), ask_one_in=rate) as http,
        patch("app.log.info") as log,
    ):
        body = http.post("/decide", json=payment).json()
    assert body["answer"] == answer
    assert body["asked_instead"] is instead
    assert json.loads(log.call_args.args[0])["asked_instead"] is instead
    decision = json.loads(capture.sent[1][2])
    assert decision["answer"] == answer
    assert decision["ask_one_in"] == recorded


def test_normal_decision() -> None:
    model = Model(0.01)
    with client(Store(), model) as http:
        answer = http.post("/decide", json=paid())
    body = answer.json()
    assert answer.status_code == 200
    assert body["answer"] == "pass"
    assert body["decided_by"] == "model"
    assert body["why_rule"] is None
    assert body["numbers"]["payments_now"] == 3
    assert body["numbers"]["times_usual"] is None
    assert body["numbers"]["known_shop"] == 0
    assert body["points"] == 0.01
    assert model.calls == 2
    assert model.seen[-1] == {
        "payments_now": 3,
        "amount_now": 360_000,
        "amount": 60_000,
        "times_usual": None,
        "known_shop": 0,
    }


def test_store_late_falls_back_without_asking_the_model() -> None:
    model = Model(0.9)
    store = Store(delay=0.2)
    with client(store, model) as http:
        started = time.perf_counter()
        body = http.post("/decide", json=paid()).json()
        elapsed = time.perf_counter() - started
    assert elapsed < 0.15
    assert body["decided_by"] == "rule"
    assert body["why_rule"] == "store"
    assert body["stored"] is None
    assert body["numbers"] is None
    assert body["answer"] == "pass"
    assert model.calls == 1


def test_store_broken_falls_back() -> None:
    model = Model(0.9)
    with client(Store(error=RuntimeError("down")), model) as http:
        body = http.post("/decide", json=paid(amount=3_000_000)).json()
    assert body["why_rule"] == "store"
    assert body["answer"] == "ask"
    assert model.calls == 1


def test_model_late_falls_back() -> None:
    model = Model(delay=0.2)
    with client(Store(), model) as http:
        started = time.perf_counter()
        body = http.post("/decide", json=paid()).json()
        elapsed = time.perf_counter() - started
    assert elapsed < 0.15
    assert body["why_rule"] == "model"
    assert body["decided_by"] == "rule"
    assert body["numbers"]["payments_now"] == 3
    assert body["points"] is None


def test_model_broken_falls_back() -> None:
    with client(Store(), Model(error=RuntimeError("down"))) as http:
        body = http.post("/decide", json=paid()).json()
    assert body["why_rule"] == "model"
    assert body["answer"] == "pass"


def test_points_out_of_range_falls_back() -> None:
    with client(Store(), Model(points=1.5)) as http:
        body = http.post("/decide", json=paid()).json()
    assert body["why_rule"] == "model"
    assert body["points"] is None


def test_expired_count_is_treated_as_zero() -> None:
    seen = int((datetime.now(UTC) - timedelta(hours=2)).timestamp())
    store = Store(
        {
            "payments_1h": [9],
            "amount_1h": [900_000],
            "payments_1h__ts": [seen],
            "amount_1h__ts": [seen],
            "payments_30d": [None],
            "amount_30d": [None],
            "shops_30d": [None],
            "payments_30d__ts": [None],
            "amount_30d__ts": [None],
            "shops_30d__ts": [None],
        }
    )
    with client(store, Model(0.01)) as http:
        body = http.post("/decide", json=paid(amount=40_000)).json()
    assert body["stored"]["expired"] is True
    assert body["stored"]["payments_1h"] == 9
    assert body["numbers"] == {
        "payments_now": 1,
        "amount_now": 40_000,
        "amount": 40_000,
        "times_usual": None,
        "known_shop": 0,
    }
    assert body["decided_by"] == "model"


def test_unknown_card_starts_from_zero() -> None:
    store = Store(
        {
            "payments_1h": [None],
            "amount_1h": [None],
            "payments_1h__ts": [None],
            "amount_1h__ts": [None],
            "payments_30d": [None],
            "amount_30d": [None],
            "shops_30d": [None],
            "payments_30d__ts": [None],
            "amount_30d__ts": [None],
            "shops_30d__ts": [None],
        }
    )
    with client(store, Model(0.01)) as http:
        body = http.post("/decide", json=paid(card_id="nobody", amount=40_000)).json()
    assert body["stored"]["payments_1h"] is None
    assert body["numbers"]["payments_now"] == 1
    assert body["decided_by"] == "model"


def test_bad_input() -> None:
    with client(Store(), Model()) as http:
        assert http.post("/decide", json=paid(amount=0)).status_code == 422
        assert http.post("/decide", json=paid(card_id="")).status_code == 422
        long_card = "c" * 41
        assert http.post("/decide", json=paid(card_id=long_card)).status_code == 422
        naive = paid()
        naive["paid_at"] = "2026-12-30T12:00:00"
        assert http.post("/decide", json=naive).status_code == 422


def test_pod_stays_ready_when_the_model_dies() -> None:
    model = Model()
    with client(Store(), model) as http:
        model.error = RuntimeError("down")
        assert http.get("/readyz").status_code == 200
        body = http.post("/decide", json=paid()).json()
    assert body["why_rule"] == "model"


def test_pod_waits_for_a_model_that_never_answered() -> None:
    model = Model()
    model.calls = 1
    model.error = RuntimeError("not in service yet")
    with client(Store(), model) as http:
        assert http.get("/readyz").status_code == 503
        model.error = None
        assert http.get("/readyz").status_code == 200


def test_decision_is_recorded_with_the_payment() -> None:
    capture = Capture()
    events = Events(capture)
    with client(Store(), Model(0.01), events=events) as http:
        answer = http.post(
            "/decide",
            json=paid(
                payment_id="p0000001",
                shop_id="s12",
                paid_at="2026-11-01T03:04:05.678999+00:00",
            ),
        )
        body = answer.json()
    assert answer.status_code == 200
    topics = [topic for topic, _, _ in capture.sent]
    assert topics == ["payments", "decisions"]
    payment = json.loads(capture.sent[0][2])
    decision = json.loads(capture.sent[1][2])
    assert payment["payment_id"] == "p0000001"
    assert set(decision) == CONTRACT
    assert decision["payment_id"] == "p0000001"
    assert decision["card_id"] == "c01901"
    assert decision["answer"] == body["answer"]
    assert decision["decided_by"] == "model"
    assert decision["why_rule"] is None
    assert decision["payments_now"] == 3
    assert decision["amount_now"] == 360_000
    assert decision["amount"] == 60_000
    assert decision["points"] == 0.01
    assert decision["model_version"] == "1"
    assert decision["ask_above"] == 0.02
    assert decision["block_above"] == 0.27
    assert decision["total_ms"] == body["milliseconds"]["total"]
    assert decision["ask_one_in"] == 20
    assert decision["times_usual"] is None
    assert decision["known_shop"] == 0
    assert capture.sent[0][1] == b"c01901"
    assert capture.sent[1][1] == b"c01901"


def test_payment_json_matches_the_simulator() -> None:
    capture = Capture()
    events = Events(capture)
    with client(Store(), Model(0.01), events=events) as http:
        http.post(
            "/decide",
            json=paid(
                payment_id="p0000001",
                shop_id="s12",
                paid_at="2026-11-01T10:04:05.678999+07:00",
            ),
        )
    expected = (
        '{"payment_id":"p0000001","card_id":"c01901","shop_id":"s12",'
        '"amount":60000,"paid_at":"2026-11-01T03:04:05.678Z"}'
    )
    assert capture.sent[0][2] == expected.encode()


def test_answer_comes_when_the_producer_raises() -> None:
    events = Events(Boom())
    with client(Store(), Model(0.01), events=events) as http:
        answer = http.post("/decide", json=paid())
    assert answer.status_code == 200
    assert answer.json()["answer"] == "pass"


def test_try_records_nothing() -> None:
    capture = Capture()
    events = Events(capture)
    with client(Store(), Model(0.9), events=events, ask_one_in=1) as http:
        by_card = http.post("/try", json={"card_id": "c01901", "amount": 60_000})
        by_counts = http.post(
            "/try",
            json={"payments_1h": 4, "amount_1h": 4_048_000, "amount": 135_000},
        )
    assert by_card.status_code == 200
    assert by_counts.status_code == 200
    for response in (by_card, by_counts):
        assert response.json()["answer"] == "block"
        assert response.json()["asked_instead"] is False
    assert capture.sent == []


def test_try_needs_card_or_counts() -> None:
    with client(Store(), Model()) as http:
        both = http.post(
            "/try",
            json={
                "card_id": "c01901",
                "payments_1h": 4,
                "amount_1h": 1000,
                "amount": 60_000,
            },
        )
        neither = http.post("/try", json={"amount": 60_000})
        half = http.post("/try", json={"payments_1h": 4, "amount": 60_000})
    assert both.status_code == 422
    assert neither.status_code == 422
    assert half.status_code == 422


def test_confirm_is_recorded() -> None:
    capture = Capture()
    events = Events(capture)
    with client(Store(), Model(), events=events) as http:
        answer = http.post(
            "/confirm",
            json={"payment_id": "p1", "card_id": "c01901", "confirmed": False},
        )
    assert answer.status_code == 200
    assert answer.json() == {}
    assert capture.sent[0][0] == "confirmations"
    body = json.loads(capture.sent[0][2])
    assert body["payment_id"] == "p1"
    assert body["card_id"] == "c01901"
    assert body["confirmed"] is False
    assert body["answered_at"].endswith("Z")


def test_habits_give_times_usual_and_known_shop() -> None:
    seen = int((datetime.now(UTC) - timedelta(hours=2)).timestamp())
    store = Store(
        fresh_row(
            payments_30d=4,
            amount_30d=200_000,
            shops_30d=["s1", "s9"],
            habits_seen=seen,
        )
    )
    model = Model(0.01)
    with client(store, model) as http:
        body = http.post("/decide", json=paid(shop_id="s1", amount=100_000)).json()
    assert body["stored"]["payments_30d"] == 4
    assert body["stored"]["amount_30d"] == 200_000
    assert body["stored"]["shops_30d"] == 2
    assert body["numbers"]["times_usual"] == 2.0
    assert body["numbers"]["known_shop"] == 1
    assert model.seen[-1]["times_usual"] == 2.0
    assert model.seen[-1]["known_shop"] == 1


def test_unknown_shop_is_not_known() -> None:
    seen = int((datetime.now(UTC) - timedelta(hours=2)).timestamp())
    store = Store(
        fresh_row(
            payments_30d=4,
            amount_30d=200_000,
            shops_30d=["s9"],
            habits_seen=seen,
        )
    )
    with client(store, Model(0.01)) as http:
        body = http.post("/decide", json=paid(shop_id="s1", amount=50_000)).json()
    assert body["numbers"]["times_usual"] == 1.0
    assert body["numbers"]["known_shop"] == 0


def test_store_failure_records_unknown_habits() -> None:
    capture = Capture()
    with client(Store(error=RuntimeError("down")), Model(0.9), Events(capture)) as http:
        http.post("/decide", json=paid())
    decision = json.loads(capture.sent[1][2])
    assert decision["times_usual"] is None
    assert decision["known_shop"] is None


def test_try_with_card_can_name_the_shop() -> None:
    seen = int((datetime.now(UTC) - timedelta(hours=2)).timestamp())
    store = Store(
        fresh_row(
            payments_30d=2,
            amount_30d=100_000,
            shops_30d=["s12"],
            habits_seen=seen,
        )
    )
    with client(store, Model(0.01)) as http:
        named = http.post(
            "/try",
            json={"card_id": "c01901", "shop_id": "s12", "amount": 50_000},
        ).json()
        unnamed = http.post("/try", json={"card_id": "c01901", "amount": 50_000}).json()
    assert named["numbers"]["known_shop"] == 1
    assert unnamed["numbers"]["known_shop"] == 0
    assert named["numbers"]["times_usual"] == 1.0


def test_try_typed_habits() -> None:
    with client(Store(), Model(0.01)) as http:
        missing = http.post(
            "/try",
            json={"payments_1h": 1, "amount_1h": 10_000, "amount": 80_000},
        ).json()
        known = http.post(
            "/try",
            json={
                "payments_1h": 1,
                "amount_1h": 10_000,
                "amount": 80_000,
                "usual_amount": 40_000,
                "known_shop": True,
            },
        ).json()
        zero = http.post(
            "/try",
            json={
                "payments_1h": 1,
                "amount_1h": 10_000,
                "amount": 80_000,
                "usual_amount": 0,
            },
        )
    assert missing["numbers"]["times_usual"] is None
    assert missing["numbers"]["known_shop"] == 0
    assert known["numbers"]["times_usual"] == 2.0
    assert known["numbers"]["known_shop"] == 1
    assert known["stored"]["payments_30d"] == 1
    assert known["stored"]["amount_30d"] == 40_000
    assert known["stored"]["shops_30d"] == 1
    assert zero.status_code == 422


def test_answer_json_has_no_nan() -> None:
    with client(Store(), Model(0.01)) as http:
        raw = http.post("/decide", json=paid()).text
    assert "NaN" not in raw
    assert json.loads(raw)["numbers"]["times_usual"] is None


def test_expired_habits_count_as_missing() -> None:
    hour = int((datetime.now(UTC) - timedelta(minutes=5)).timestamp())
    habits = int((datetime.now(UTC) - timedelta(days=4)).timestamp())
    store = Store(
        {
            "payments_1h": [2],
            "amount_1h": [300_000],
            "payments_1h__ts": [hour],
            "amount_1h__ts": [hour],
            "payments_30d": [4],
            "amount_30d": [200_000],
            "shops_30d": [["s1"]],
            "payments_30d__ts": [habits],
            "amount_30d__ts": [habits],
            "shops_30d__ts": [habits],
        }
    )
    with client(store, Model(0.01)) as http:
        body = http.post("/decide", json=paid(shop_id="s1", amount=100_000)).json()
    assert body["stored"]["payments_30d"] is None
    assert body["stored"]["shops_30d"] is None
    assert body["numbers"]["times_usual"] is None
    assert body["numbers"]["known_shop"] == 0


def test_page_asks_for_the_habit_fields() -> None:
    with client(Store(), Model()) as http:
        page = http.get("/").text
    assert 'id="shop"' in page
    assert 'id="usual"' in page
    assert 'id="known"' in page
    assert "chỗ quen" in page
    assert "lần mức thường ngày" in page
