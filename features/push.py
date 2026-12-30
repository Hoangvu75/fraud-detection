import json
import os
import signal
from pathlib import Path
from types import FrameType

import pandas as pd
from confluent_kafka import Consumer, KafkaError, Message
from feast import FeatureStore
from feast.data_source import PushMode

running = True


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


def main() -> None:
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
    try:
        while running:
            messages = consumer.consume(num_messages=100, timeout=1.0)
            rows = rows_from(messages)
            if not rows:
                continue
            frame = pd.DataFrame(rows)
            frame["paid_at"] = pd.to_datetime(frame["paid_at"], format="ISO8601")
            store.push("card_1h", frame, to=PushMode.ONLINE)
            consumer.commit(asynchronous=False)
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
