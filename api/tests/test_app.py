import time
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient

from app import create_app
from decide import Limits, Rule

LIMITS = Limits(0.02, 0.27)
RULE = Rule(2_000_000, 4)


class Online:
    def __init__(self, row: dict[str, list[Any]]) -> None:
        self.row = row

    def to_dict(self, include_event_timestamps: bool = False) -> dict[str, list[Any]]:
        return self.row


def fresh_row(payments: int = 2, amount: int = 300_000) -> dict[str, list[Any]]:
    seen = int((datetime.now(UTC) - timedelta(minutes=5)).timestamp())
    return {
        "payments_1h": [payments],
        "amount_1h": [amount],
        "payments_1h__ts": [seen],
        "amount_1h__ts": [seen],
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

    def __call__(self, payments_now: int, amount_now: int, amount: int) -> object:
        self.calls += 1
        if self.delay and self.calls > 1:
            time.sleep(self.delay)
        if self.error and self.calls > 1:
            raise self.error
        if self.calls > 1:
            return self.points
        return 0.01


def client(store: Store, model: Model) -> TestClient:
    return TestClient(
        create_app(
            store=store,
            model=model,
            endpoint="fraud",
            version="1",
            limits=LIMITS,
            rule=RULE,
        )
    )


def test_normal_decision() -> None:
    model = Model(0.01)
    with client(Store(), model) as http:
        answer = http.post("/decide", json={"card_id": "c01901", "amount": 60_000})
    body = answer.json()
    assert answer.status_code == 200
    assert body["answer"] == "pass"
    assert body["decided_by"] == "model"
    assert body["why_rule"] is None
    assert body["numbers"]["payments_now"] == 3
    assert body["points"] == 0.01
    assert model.calls == 2


def test_store_late_falls_back_without_asking_the_model() -> None:
    model = Model(0.9)
    store = Store(delay=0.2)
    with client(store, model) as http:
        started = time.perf_counter()
        body = http.post("/decide", json={"card_id": "c01901", "amount": 60_000}).json()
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
        body = http.post(
            "/decide", json={"card_id": "c01901", "amount": 3_000_000}
        ).json()
    assert body["why_rule"] == "store"
    assert body["answer"] == "ask"
    assert model.calls == 1


def test_model_late_falls_back() -> None:
    model = Model(delay=0.2)
    with client(Store(), model) as http:
        started = time.perf_counter()
        body = http.post("/decide", json={"card_id": "c01901", "amount": 60_000}).json()
        elapsed = time.perf_counter() - started
    assert elapsed < 0.15
    assert body["why_rule"] == "model"
    assert body["decided_by"] == "rule"
    assert body["numbers"]["payments_now"] == 3
    assert body["points"] is None


def test_model_broken_falls_back() -> None:
    with client(Store(), Model(error=RuntimeError("down"))) as http:
        body = http.post("/decide", json={"card_id": "c01901", "amount": 60_000}).json()
    assert body["why_rule"] == "model"
    assert body["answer"] == "pass"


def test_points_out_of_range_falls_back() -> None:
    with client(Store(), Model(points=1.5)) as http:
        body = http.post("/decide", json={"card_id": "c01901", "amount": 60_000}).json()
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
        }
    )
    with client(store, Model(0.01)) as http:
        body = http.post("/decide", json={"card_id": "c01901", "amount": 40_000}).json()
    assert body["stored"]["expired"] is True
    assert body["stored"]["payments_1h"] == 9
    assert body["numbers"] == {
        "payments_now": 1,
        "amount_now": 40_000,
        "amount": 40_000,
    }
    assert body["decided_by"] == "model"


def test_unknown_card_starts_from_zero() -> None:
    store = Store(
        {
            "payments_1h": [None],
            "amount_1h": [None],
            "payments_1h__ts": [None],
            "amount_1h__ts": [None],
        }
    )
    with client(store, Model(0.01)) as http:
        body = http.post("/decide", json={"card_id": "nobody", "amount": 40_000}).json()
    assert body["stored"]["payments_1h"] is None
    assert body["numbers"]["payments_now"] == 1
    assert body["decided_by"] == "model"


def test_bad_input() -> None:
    with client(Store(), Model()) as http:
        assert (
            http.post("/decide", json={"card_id": "c01901", "amount": 0}).status_code
            == 422
        )
        assert (
            http.post("/decide", json={"card_id": "", "amount": 10}).status_code == 422
        )
        long_card = "c" * 41
        assert (
            http.post("/decide", json={"card_id": long_card, "amount": 10}).status_code
            == 422
        )


def test_pod_stays_ready_when_the_model_dies() -> None:
    model = Model()
    with client(Store(), model) as http:
        model.error = RuntimeError("down")
        assert http.get("/readyz").status_code == 200
        body = http.post("/decide", json={"card_id": "c01901", "amount": 60_000}).json()
    assert body["why_rule"] == "model"


def test_pod_waits_for_a_model_that_never_answered() -> None:
    model = Model()
    model.calls = 1
    model.error = RuntimeError("not in service yet")
    with client(Store(), model) as http:
        assert http.get("/readyz").status_code == 503
        model.error = None
        assert http.get("/readyz").status_code == 200
