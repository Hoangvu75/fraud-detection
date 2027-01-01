import json
from collections.abc import Mapping
from threading import Event

import pandas as pd
import pytest

import customers
from live import Live, Outgoing, rows_to_send, stopped_ids


def script() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "payment_id": ["p1", "p2", "p3", "p4", "p5"],
            "card_id": ["c0", "c1", "c0", "c1", "c0"],
            "partition": [0, 1, 0, 1, 0],
        }
    )


def test_nothing_sent_before() -> None:
    rows = script()
    left = rows_to_send(rows, {})
    pd.testing.assert_frame_equal(left, rows)


def test_two_partitions_at_different_positions() -> None:
    rows = script()
    left = rows_to_send(rows, {0: ["p1"], 1: ["p4"]})
    assert list(left["payment_id"]) == ["p3", "p5"]


def test_everything_sent() -> None:
    rows = script()
    left = rows_to_send(rows, {0: ["p5"], 1: ["p4"]})
    assert left.empty
    assert list(left.columns) == list(rows.columns)


def test_unknown_payment_raises() -> None:
    with pytest.raises(RuntimeError, match="unknown payment_id"):
        rows_to_send(script(), {0: ["missing"]})


def test_several_ids_and_a_swap() -> None:
    rows = script()
    left = rows_to_send(rows, {0: ["p5", "p3"], 1: ["p2", "p4"]})
    assert left.empty
    left = rows_to_send(rows, {0: ["p3", "p1"], 1: ["p2"]})
    assert list(left["payment_id"]) == ["p4", "p5"]


def decision(payment_id: str, answer: str) -> tuple[str, str]:
    return (
        "decisions",
        json.dumps({"payment_id": payment_id, "answer": answer}, separators=(",", ":")),
    )


def confirmation(payment_id: str, confirmed: bool) -> tuple[str, str]:
    return (
        "confirmations",
        json.dumps(
            {"payment_id": payment_id, "confirmed": confirmed}, separators=(",", ":")
        ),
    )


def test_stopped_block() -> None:
    assert stopped_ids([decision("p1", "block")]) == {"p1"}


def test_stopped_ask_without_reply() -> None:
    assert stopped_ids([decision("p1", "ask")]) == {"p1"}


def test_stopped_ask_with_yes() -> None:
    assert stopped_ids([decision("p1", "ask"), confirmation("p1", True)]) == set()


def test_stopped_ask_with_no() -> None:
    assert stopped_ids([decision("p1", "ask"), confirmation("p1", False)]) == {"p1"}


def test_stopped_reply_before_decision() -> None:
    items = [confirmation("p1", True), decision("p1", "ask")]
    assert stopped_ids(items) == set()
    items = [confirmation("p1", False), decision("p1", "ask")]
    assert stopped_ids(items) == {"p1"}


def test_confirm_shares_and_same_twice() -> None:
    honest = [customers.reply(f"h{i}", False)[1] for i in range(10_000)]
    stolen = [customers.reply(f"s{i}", True)[1] for i in range(10_000)]
    assert 0.93 < sum(honest) / len(honest) < 0.97
    assert 0.08 < sum(stolen) / len(stolen) < 0.12
    assert honest == [customers.reply(f"h{i}", False)[1] for i in range(10_000)]
    assert stolen == [customers.reply(f"s{i}", True)[1] for i in range(10_000)]
    delays = [customers.reply(f"h{i}", False)[0] for i in range(100)]
    assert all(5.0 <= delay <= 40.0 for delay in delays)


class FakeClock:
    def __init__(self, now: float, halt: Event) -> None:
        self.now = now
        self.halt = halt

    def time(self) -> float:
        return self.now

    def monotonic(self) -> float:
        return self.now

    def wait(self, seconds: float) -> None:
        del seconds
        self.halt.set()


class FakeApi:
    def __init__(self, answer: str = "pass", fail: bool = False) -> None:
        self.answer = answer
        self.fail = fail
        self.decides: list[dict[str, object]] = []
        self.confirms: list[tuple[str, str, bool]] = []

    def decide(self, payment: Mapping[str, object]) -> str:
        self.decides.append(dict(payment))
        if self.fail:
            raise RuntimeError("api down")
        return self.answer

    def confirm(self, payment_id: str, card_id: str, confirmed: bool) -> None:
        self.confirms.append((payment_id, card_id, confirmed))


class FakeProducer:
    def __init__(self) -> None:
        self.sent: list[tuple[str, bytes, bytes]] = []

    def produce(
        self,
        topic: str,
        *,
        key: bytes,
        value: bytes,
        partition: int,
        on_delivery: object,
    ) -> None:
        del partition, on_delivery
        self.sent.append((topic, key, value))

    def poll(self, timeout: float) -> int:
        del timeout
        return 0

    def flush(self, timeout: float) -> int:
        del timeout
        return 0


def payment_item(when: float, payment_id: str = "p1") -> Outgoing:
    value = json.dumps(
        {
            "payment_id": payment_id,
            "card_id": "c0",
            "shop_id": "s0",
            "amount": 1000,
            "paid_at": "2026-12-01T00:00:00.000Z",
        },
        separators=(",", ":"),
    ).encode()
    return (when, "payments", 0, b"c0", value)


def complaint_item(when: float, payment_id: str = "p1") -> Outgoing:
    value = json.dumps(
        {"payment_id": payment_id, "reported_at": "2026-12-10T00:00:00.000000Z"},
        separators=(",", ":"),
    ).encode()
    return (when, "complaints", 0, payment_id.encode(), value)


def play(
    items: list[Outgoing],
    api: FakeApi,
    producer: FakeProducer,
    stopped: set[str] | None = None,
    now: float = 1_000_000.0,
) -> None:
    halt = Event()
    Live(
        iter(items),
        api,
        producer,
        FakeClock(now, halt),
        halt,
        set() if stopped is None else stopped,
        set(),
    ).loop()


def test_old_payment_skips_api() -> None:
    now = 1_000_000.0
    api = FakeApi()
    producer = FakeProducer()
    play([payment_item(now - 31)], api, producer, now=now)
    assert api.decides == []
    assert [topic for topic, _, _ in producer.sent] == ["payments"]


def test_api_error_falls_back_to_topic() -> None:
    now = 1_000_000.0
    api = FakeApi(fail=True)
    producer = FakeProducer()
    play([payment_item(now - 1)], api, producer, now=now)
    assert len(api.decides) == 1
    assert [topic for topic, _, _ in producer.sent] == ["payments"]


def test_stopped_complaint_skipped() -> None:
    now = 1_000_000.0
    api = FakeApi()
    producer = FakeProducer()
    play([complaint_item(now)], api, producer, stopped={"p1"}, now=now)
    assert producer.sent == []


def test_complaint_without_decision_sent() -> None:
    now = 1_000_000.0
    api = FakeApi()
    producer = FakeProducer()
    play([complaint_item(now)], api, producer, now=now)
    assert [topic for topic, _, _ in producer.sent] == ["complaints"]


def test_pass_does_not_write_payments() -> None:
    now = 1_000_000.0
    api = FakeApi(answer="pass")
    producer = FakeProducer()
    play([payment_item(now - 1)], api, producer, now=now)
    assert len(api.decides) == 1
    assert producer.sent == []
