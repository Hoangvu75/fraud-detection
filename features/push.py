import json
import logging
import os
import signal
import time
from pathlib import Path
from types import FrameType

import pandas as pd
from confluent_kafka import Consumer, KafkaError, Message
from feast import FeatureStore
from feast.data_source import PushMode

running = True
log = logging.getLogger("push")


def stop(signum: int, frame: FrameType | None) -> None:
    global running
    running = False


def rows_from(messages: list[Message]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for message in messages:
        error = message.error()
        if error is not None:
            if error.code() == KafkaError._PARTITION_EOF:
                continue
            raise RuntimeError(error)
        payload = message.value()
        if payload is None:
            raise RuntimeError("Kafka message has no value")
        rows.append(json.loads(payload))
    return rows


def last_of_each_card(frame: pd.DataFrame) -> pd.DataFrame:
    return frame.drop_duplicates("card_id", keep="last")


def main() -> None:
    logging.basicConfig(format="%(asctime)s %(message)s")
    log.setLevel(logging.INFO)
    signal.signal(signal.SIGTERM, stop)
    store = FeatureStore(repo_path=str(Path(__file__).resolve().parent))
    consumer = Consumer(
        {
            "bootstrap.servers": os.environ["KAFKA"],
            "group.id": "card_1h",
            "enable.auto.commit": False,
            # A new group must pick a start; earliest lets the trial read messages already on the topic.
            "auto.offset.reset": "earliest",
        }
    )
    consumer.subscribe(["card_1h"])
    pushed = 0
    newest: pd.Timestamp | None = None
    minute_started = time.monotonic()
    try:
        while running:
            messages = consumer.consume(num_messages=100, timeout=1.0)
            rows = rows_from(messages)
            if rows:
                frame = pd.DataFrame(rows)
                frame["paid_at"] = pd.to_datetime(frame["paid_at"], format="ISO8601")
                frame = last_of_each_card(frame)
                store.push("card_1h_push", frame, to=PushMode.ONLINE)
                consumer.commit(asynchronous=False)
                pushed += len(frame)
                latest = frame["paid_at"].max()
                if newest is None or latest > newest:
                    newest = latest
            if time.monotonic() - minute_started >= 60:
                log.info("%s rows pushed, newest %s", pushed, newest)
                pushed = 0
                newest = None
                minute_started = time.monotonic()
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
