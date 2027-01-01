import heapq
import json
import logging
import os
import signal
import time
import urllib.error
import urllib.request
import zlib
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import chain
from pathlib import Path
from threading import Event
from types import FrameType
from typing import Protocol, cast

import pandas as pd
from confluent_kafka import Consumer, KafkaError, Message, Producer, TopicPartition

import customers

log = logging.getLogger("live")
stop = Event()
Outgoing = tuple[float, str, int, bytes, bytes]
Reply = tuple[float, str, str, bool]
# Nobody can still decide a payment this old after the process was down.
LATE_SECONDS = 30
API_SECONDS = 2
LAST_MESSAGES = 50


class Clock(Protocol):
    def time(self) -> float: ...
    def monotonic(self) -> float: ...
    def wait(self, seconds: float) -> None: ...


class DecisionApi(Protocol):
    def decide(self, payment: Mapping[str, object]) -> str: ...
    def confirm(self, payment_id: str, card_id: str, confirmed: bool) -> None: ...


class Sink(Protocol):
    def produce(
        self,
        topic: str,
        *,
        key: bytes,
        value: bytes,
        partition: int,
        on_delivery: Callable[[KafkaError | None, Message], None],
    ) -> None: ...

    def poll(self, timeout: float) -> int: ...

    def flush(self, timeout: float) -> int: ...


class WallClock:
    def time(self) -> float:
        return time.time()

    def monotonic(self) -> float:
        return time.monotonic()

    def wait(self, seconds: float) -> None:
        stop.wait(seconds)


@dataclass
class Counts:
    asked: int = 0
    without_api: int = 0
    passed: int = 0
    asks: int = 0
    blocked: int = 0
    confirmed: int = 0
    last_paid: str | None = None


def halt(signum: int, frame: FrameType | None) -> None:
    stop.set()


def partition_of(key: str, count: int) -> int:
    return zlib.crc32(key.encode()) % count


def rows_to_send(
    rows: pd.DataFrame, last_payment: Mapping[int, Sequence[str]]
) -> pd.DataFrame:
    rows = rows.reset_index(drop=True)
    ids, parts = rows["payment_id"].astype(str), rows["partition"].astype(int)
    first: dict[str, int] = {}
    for at, payment_id in enumerate(ids):
        first.setdefault(str(payment_id), int(at))
    last_at = {int(part): -1 for part in parts.unique()}
    for partition, payment_ids in last_payment.items():
        furthest = -1
        for payment_id in payment_ids:
            if payment_id not in first:
                raise RuntimeError(f"unknown payment_id {payment_id}")
            at = first[payment_id]
            if int(parts.iloc[at]) != partition:
                raise RuntimeError(
                    f"payment_id {payment_id} is not on partition {partition}"
                )
            furthest = max(furthest, at)
        last_at[partition] = furthest
    cutoff = parts.map(last_at).fillna(-1)
    return rows.loc[rows.index.to_numpy() > cutoff.to_numpy()].reset_index(drop=True)


def required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is missing")
    return value


def live_from() -> pd.Timestamp:
    moment = datetime.fromisoformat(required("LIVE_FROM"))
    if moment.tzinfo is None:
        raise RuntimeError("LIVE_FROM must include a time zone")
    return pd.Timestamp(moment).tz_convert("UTC")


def millis(moment: pd.Timestamp) -> str:
    utc = moment.tz_convert("UTC")
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def micros(moment: pd.Timestamp) -> str:
    utc = moment.tz_convert("UTC")
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond:06d}Z"


def payment_value(record: Mapping[str, object]) -> str:
    return json.dumps(
        {
            "payment_id": str(record["payment_id"]),
            "card_id": str(record["card_id"]),
            "shop_id": str(record["shop_id"]),
            "amount": int(str(record["amount"])),
            "paid_at": millis(pd.Timestamp(cast(datetime, record["paid_at"]))),
        },
        separators=(",", ":"),
    )


def complaint_value(record: Mapping[str, object]) -> str:
    return json.dumps(
        {
            "payment_id": str(record["payment_id"]),
            "reported_at": micros(pd.Timestamp(cast(datetime, record["reported_at"]))),
        },
        separators=(",", ":"),
    )


@dataclass(frozen=True)
class Stream:
    topic: str
    key: str
    when: str
    value: Callable[[Mapping[str, object]], str]


payments = Stream("payments", "card_id", "paid_at", payment_value)
complaints = Stream("complaints", "payment_id", "reported_at", complaint_value)


def topic_count(consumer: Consumer, topic: str) -> int:
    found = consumer.list_topics(topic, timeout=15).topics.get(topic)
    if found is None or found.error is not None:
        raise RuntimeError(f"topic {topic} is missing")
    return len(found.partitions)


def take(consumer: Consumer, topic: str, partition: int, count: int) -> list[bytes]:
    got: list[bytes] = []
    while len(got) < count:
        message = consumer.poll(15)
        if message is None:
            raise RuntimeError(f"no message on {topic} partition {partition}")
        error = message.error()
        if error is not None:
            raise RuntimeError(error)
        payload = message.value()
        if payload is None:
            raise RuntimeError(f"empty value on {topic} partition {partition}")
        got.append(payload)
    return got


def last_ids(consumer: Consumer, stream: Stream, count: int) -> dict[int, list[str]]:
    last: dict[int, list[str]] = {}
    for partition in range(count):
        low, high = consumer.get_watermark_offsets(
            TopicPartition(stream.topic, partition), timeout=15
        )
        if high <= low:
            continue
        start = max(low, high - LAST_MESSAGES)
        consumer.assign([TopicPartition(stream.topic, partition, start)])
        payloads = take(consumer, stream.topic, partition, high - start)
        last[partition] = [
            str(json.loads(payload)["payment_id"]) for payload in payloads
        ]
    return last


def pending(
    stream: Stream, folder: Path, start: pd.Timestamp, consumer: Consumer
) -> pd.DataFrame:
    # Nothing before LIVE_FROM is sent, so unread history never enters memory.
    rows = pd.read_parquet(
        folder / f"{stream.topic}.parquet", filters=[(stream.when, ">=", start)]
    )
    rows[stream.when] = pd.to_datetime(rows[stream.when], utc=True)
    rows = rows.reset_index(drop=True)
    count = topic_count(consumer, stream.topic)
    rows["partition"] = [partition_of(str(key), count) for key in rows[stream.key]]
    return rows_to_send(rows, last_ids(consumer, stream, count))


def outgoing(stream: Stream, rows: pd.DataFrame) -> Iterator[Outgoing]:
    names = list(rows.columns)
    for values in zip(*(rows[name] for name in names), strict=True):
        record = dict(zip(names, values, strict=True))
        when = pd.Timestamp(cast(datetime, record[stream.when]))
        yield (
            when.timestamp(),
            stream.topic,
            int(str(record["partition"])),
            str(record[stream.key]).encode(),
            stream.value(record).encode(),
        )


def stopped_ids(items: Iterable[tuple[str, bytes | str]]) -> set[str]:
    asked: set[str] = set()
    blocked: set[str] = set()
    confirmed: set[str] = set()
    for topic, value in items:
        payload = json.loads(value)
        payment_id = str(payload["payment_id"])
        if topic == "decisions":
            answer = str(payload["answer"])
            asked.discard(payment_id)
            blocked.discard(payment_id)
            if answer == "ask":
                asked.add(payment_id)
            elif answer == "block":
                blocked.add(payment_id)
        elif topic == "confirmations" and payload["confirmed"]:
            confirmed.add(payment_id)
    return blocked | (asked - confirmed)


def read_topic(consumer: Consumer, topic: str) -> Iterator[tuple[str, bytes]]:
    count = topic_count(consumer, topic)
    starts: dict[int, int] = {}
    ends: dict[int, int] = {}
    assigned: list[TopicPartition] = []
    for partition in range(count):
        low, high = consumer.get_watermark_offsets(
            TopicPartition(topic, partition), timeout=15
        )
        starts[partition] = low
        ends[partition] = high
        if high > low:
            assigned.append(TopicPartition(topic, partition, low))
    if not assigned:
        return
    consumer.assign(assigned)
    got = {partition: 0 for partition in starts if ends[partition] > starts[partition]}
    while any(
        got[partition] < ends[partition] - starts[partition] for partition in got
    ):
        message = consumer.poll(15)
        if message is None:
            raise RuntimeError(f"timed out reading {topic}")
        error = message.error()
        if error is not None:
            raise RuntimeError(error)
        payload = message.value()
        if payload is None:
            raise RuntimeError(f"empty value on {topic}")
        part = message.partition()
        if part is None or part not in got:
            continue
        got[part] += 1
        yield topic, payload


def flush(producer: Sink) -> None:
    left = producer.flush(30)
    if left:
        raise RuntimeError(f"{left} messages still waiting")


def send(
    producer: Sink,
    item: Outgoing,
    delivered: Callable[[KafkaError | None, Message], None],
    failed: list[KafkaError],
    halt: Event,
) -> bool:
    _, topic, partition, key, value = item
    while not halt.is_set():
        try:
            producer.produce(
                topic,
                key=key,
                value=value,
                partition=partition,
                on_delivery=delivered,
            )
            producer.poll(0)
            if failed:
                raise RuntimeError(failed[0])
            return True
        except BufferError:
            # Delivery callbacks must run before a full queue can accept the retry.
            producer.poll(1)
            if failed:
                raise RuntimeError(failed[0]) from None
    return False


def post(url: str, payload: Mapping[str, object]) -> tuple[int, bytes]:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, separators=(",", ":")).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=API_SECONDS) as response:
            return int(response.status), response.read()
    except urllib.error.HTTPError as error:
        return int(error.code), error.read()


class HttpApi:
    def __init__(self, base: str) -> None:
        self.base = base.rstrip("/")

    def decide(self, payment: Mapping[str, object]) -> str:
        status, raw = post(f"{self.base}/decide", payment)
        if status != 200:
            raise RuntimeError(f"status {status}")
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise TypeError("broken answer")
        answer = body.get("answer")
        if answer not in {"pass", "ask", "block"}:
            raise RuntimeError("broken answer")
        return str(answer)

    def confirm(self, payment_id: str, card_id: str, confirmed: bool) -> None:
        status, _ = post(
            f"{self.base}/confirm",
            {
                "payment_id": payment_id,
                "card_id": card_id,
                "confirmed": confirmed,
            },
        )
        if status != 200:
            raise RuntimeError(f"status {status}")


class Live:
    def __init__(
        self,
        due: Iterator[Outgoing],
        api: DecisionApi,
        producer: Sink,
        clock: Clock,
        halt: Event,
        stopped: set[str],
        stolen: set[str],
    ) -> None:
        self.due = due
        self.api = api
        self.producer = producer
        self.clock = clock
        self.halt = halt
        self.stopped = stopped
        self.stolen = stolen
        self.counts = Counts()
        self.replies: list[Reply] = []
        self.failed: list[KafkaError] = []
        self.upcoming: Outgoing | None = next(due, None)

    def delivered(self, error: KafkaError | None, message: Message) -> None:
        del message
        if error is not None:
            self.failed.append(error)

    def next_due(self) -> str | None:
        event_at = None if self.upcoming is None else self.upcoming[0]
        reply_at = self.replies[0][0] if self.replies else None
        if event_at is None and reply_at is None:
            return None
        reply_first = reply_at is not None and (
            event_at is None or reply_at <= event_at
        )
        when = reply_at if reply_first else event_at
        if when is None or when > self.clock.time():
            return None
        if reply_first:
            return "reply"
        assert self.upcoming is not None
        return self.upcoming[1]

    def payment(self, item: Outgoing) -> bool:
        payload = json.loads(item[4])
        payment_id = str(payload["payment_id"])
        card_id = str(payload["card_id"])
        self.counts.last_paid = str(payload["paid_at"])
        late = self.clock.time() - item[0] > LATE_SECONDS
        answer: str | None = None
        if not late:
            try:
                answer = self.api.decide(
                    {
                        "payment_id": payment_id,
                        "card_id": card_id,
                        "shop_id": str(payload["shop_id"]),
                        "amount": int(payload["amount"]),
                        "paid_at": str(payload["paid_at"]),
                    }
                )
            except Exception as error:  # noqa: BLE001
                log.warning("decide failed %s: %s", payment_id, error)
        if late or answer is None:
            # Like a card network that lets payments through while the bank cannot be reached.
            if not send(self.producer, item, self.delivered, self.failed, self.halt):
                return False
            self.counts.without_api += 1
            return True
        self.counts.asked += 1
        if answer == "pass":
            self.counts.passed += 1
        elif answer == "block":
            self.counts.blocked += 1
            self.stopped.add(payment_id)
        else:
            self.counts.asks += 1
            self.stopped.add(payment_id)
            delay, confirmed = customers.reply(payment_id, payment_id in self.stolen)
            heapq.heappush(
                self.replies,
                (
                    self.clock.time() + delay,
                    payment_id,
                    card_id,
                    confirmed,
                ),
            )
        return True

    def reply(self) -> None:
        _, payment_id, card_id, confirmed = heapq.heappop(self.replies)
        try:
            self.api.confirm(payment_id, card_id, confirmed)
        except Exception as error:  # noqa: BLE001
            log.warning("confirm failed %s: %s", payment_id, error)
        else:
            if confirmed:
                self.counts.confirmed += 1
                self.stopped.discard(payment_id)

    def complaint(self, item: Outgoing) -> bool:
        payload = json.loads(item[4])
        if str(payload["payment_id"]) in self.stopped:
            return True
        return send(self.producer, item, self.delivered, self.failed, self.halt)

    def log_line(self) -> None:
        log.info(
            "asked %s without api %s pass %s ask %s block %s confirmed %s last %s",
            self.counts.asked,
            self.counts.without_api,
            self.counts.passed,
            self.counts.asks,
            self.counts.blocked,
            self.counts.confirmed,
            self.counts.last_paid,
        )

    def loop(self) -> Counts:
        minute = self.clock.monotonic() + 60
        try:
            while not self.halt.is_set():
                while not self.halt.is_set():
                    kind = self.next_due()
                    if kind is None:
                        break
                    if kind == "reply":
                        self.reply()
                        continue
                    item = self.upcoming
                    assert item is not None
                    self.upcoming = next(self.due, None)
                    if kind == "payments":
                        if not self.payment(item):
                            break
                        continue
                    if not self.complaint(item):
                        break
                flush(self.producer)
                if self.failed:
                    raise RuntimeError(self.failed[0])
                if self.clock.monotonic() >= minute:
                    self.log_line()
                    minute = self.clock.monotonic() + 60
                if self.halt.is_set():
                    break
                times: list[float] = []
                if self.upcoming is not None:
                    times.append(self.upcoming[0])
                if self.replies:
                    times.append(self.replies[0][0])
                wait = (
                    1.0
                    if not times
                    else min(1.0, max(min(times) - self.clock.time(), 0.0))
                )
                if wait > 0:
                    self.clock.wait(wait)
        finally:
            flush(self.producer)
            if self.failed:
                raise RuntimeError(self.failed[0])
        return self.counts


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    signal.signal(signal.SIGTERM, halt)
    brokers = required("KAFKA")
    folder = Path(required("SCRIPT"))
    start = live_from()
    api = HttpApi(required("API"))
    consumer = Consumer(
        {
            "bootstrap.servers": brokers,
            "group.id": "simulator-live",
            "enable.auto.commit": False,
        }
    )
    try:
        payment_rows = pending(payments, folder, start, consumer)
        complaint_rows = pending(complaints, folder, start, consumer)
        stopped = stopped_ids(
            chain(
                read_topic(consumer, "decisions"),
                read_topic(consumer, "confirmations"),
            )
        )
    finally:
        consumer.close()

    now = pd.Timestamp(datetime.now(UTC))
    log.info("payments waiting %s", int((payment_rows["paid_at"] <= now).sum()))
    log.info("complaints waiting %s", int((complaint_rows["reported_at"] <= now).sum()))

    producer = Producer({"bootstrap.servers": brokers, "enable.idempotence": True})
    due = heapq.merge(
        outgoing(payments, payment_rows),
        outgoing(complaints, complaint_rows),
        key=lambda item: item[0],
    )
    Live(
        due,
        api,
        producer,
        WallClock(),
        stop,
        stopped,
        customers.stolen_ids(folder),
    ).loop()


if __name__ == "__main__":
    main()
