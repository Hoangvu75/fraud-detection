import heapq
import json
import logging
import os
import signal
import time
import zlib
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from types import FrameType
from typing import cast

import pandas as pd
from confluent_kafka import Consumer, KafkaError, Message, Producer, TopicPartition

log = logging.getLogger("live")
stop = Event()
Outgoing = tuple[float, str, int, bytes, bytes]


def halt(signum: int, frame: FrameType | None) -> None:
    stop.set()


def partition_of(key: str, count: int) -> int:
    return zlib.crc32(key.encode()) % count


def rows_to_send(rows: pd.DataFrame, last_payment: Mapping[int, str]) -> pd.DataFrame:
    rows = rows.reset_index(drop=True)
    ids, parts = rows["payment_id"].astype(str), rows["partition"].astype(int)
    last_at = {int(part): -1 for part in parts.unique()}
    for partition, payment_id in last_payment.items():
        hit = ids.eq(payment_id)
        if not bool(hit.any()):
            raise RuntimeError(f"unknown payment_id {payment_id}")
        at = int(rows.index[hit][0])
        if int(parts.iloc[at]) != partition:
            raise RuntimeError(
                f"payment_id {payment_id} is not on partition {partition}"
            )
        last_at[partition] = at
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


def topic_count(consumer: Consumer, stream: Stream) -> int:
    found = consumer.list_topics(stream.topic, timeout=15).topics.get(stream.topic)
    if found is None or found.error is not None:
        raise RuntimeError(f"topic {stream.topic} is missing")
    return len(found.partitions)


def last_ids(consumer: Consumer, stream: Stream, count: int) -> dict[int, str]:
    last: dict[int, str] = {}
    for partition in range(count):
        low, high = consumer.get_watermark_offsets(
            TopicPartition(stream.topic, partition), timeout=15
        )
        if high <= low:
            continue
        consumer.assign([TopicPartition(stream.topic, partition, high - 1)])
        message = consumer.poll(15)
        if message is None:
            raise RuntimeError(
                f"no last message on {stream.topic} partition {partition}"
            )
        error = message.error()
        if error is not None:
            raise RuntimeError(error)
        payload = message.value()
        if payload is None:
            raise RuntimeError(f"empty value on {stream.topic} partition {partition}")
        last[partition] = str(json.loads(payload)["payment_id"])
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
    count = topic_count(consumer, stream)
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


def flush(producer: Producer) -> None:
    left = producer.flush(30)
    if left:
        raise RuntimeError(f"{left} messages still waiting")


def send(
    producer: Producer,
    item: Outgoing,
    delivered: Callable[[KafkaError | None, Message], None],
    failed: list[KafkaError],
) -> bool:
    _, topic, partition, key, value = item
    while not stop.is_set():
        try:
            producer.produce(
                topic, key=key, value=value, partition=partition, on_delivery=delivered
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


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    signal.signal(signal.SIGTERM, halt)
    brokers, folder, start = required("KAFKA"), Path(required("SCRIPT")), live_from()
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
    finally:
        consumer.close()

    now = pd.Timestamp(datetime.now(UTC))
    log.info("payments waiting %s", int((payment_rows["paid_at"] <= now).sum()))
    log.info("complaints waiting %s", int((complaint_rows["reported_at"] <= now).sum()))

    failed: list[KafkaError] = []

    def delivered(error: KafkaError | None, message: Message) -> None:
        if error is not None:
            failed.append(error)

    producer = Producer({"bootstrap.servers": brokers, "enable.idempotence": True})
    due = heapq.merge(
        outgoing(payments, payment_rows),
        outgoing(complaints, complaint_rows),
        key=lambda item: item[0],
    )
    nxt = next(due, None)
    sent, last_paid, minute = 0, None, time.monotonic() + 60
    try:
        while not stop.is_set():
            while nxt is not None and nxt[0] <= time.time() and not stop.is_set():
                if not send(producer, nxt, delivered, failed):
                    break
                if nxt[1] == "payments":
                    sent += 1
                    last_paid = str(json.loads(nxt[4])["paid_at"])
                nxt = next(due, None)
            flush(producer)
            if failed:
                raise RuntimeError(failed[0])
            if time.monotonic() >= minute:
                log.info("payments sent %s last %s", sent, last_paid)
                minute = time.monotonic() + 60
            if stop.is_set():
                break
            wait = 1.0 if nxt is None else min(1.0, max(nxt[0] - time.time(), 0.0))
            if wait > 0:
                stop.wait(wait)
    finally:
        flush(producer)
        if failed:
            raise RuntimeError(failed[0])


if __name__ == "__main__":
    main()
