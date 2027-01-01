import heapq
import json
import logging
import os
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from confluent_kafka import Consumer, KafkaError, TopicPartition

log = logging.getLogger("api")
KEEP = timedelta(hours=24)
WAIT = timedelta(minutes=5)
LAST = 30


def when(value: object) -> datetime:
    if isinstance(value, datetime):
        moment = value
    else:
        moment = datetime.fromisoformat(str(value))
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


@dataclass(frozen=True)
class Seen:
    payment_id: str
    at: Any
    when: datetime
    card_id: Any
    amount: int
    payments_now: Any
    times_usual: Any
    known_shop: Any
    points: Any
    answer: str
    decided_by: Any
    asked_instead: bool


@dataclass(frozen=True)
class Heard:
    confirmed: bool
    when: datetime


class Recent:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.decisions: OrderedDict[str, Seen] = OrderedDict()
        self.replies: dict[str, Heard] = {}
        # A confirmation can arrive before its decision, so it waits here on its own.
        self.alone: OrderedDict[str, datetime] = OrderedDict()

    def clear(self) -> None:
        with self.lock:
            self.decisions.clear()
            self.replies.clear()
            self.alone.clear()

    def decision(self, row: dict[str, Any]) -> None:
        payment_id = str(row["payment_id"])
        seen = Seen(
            payment_id=payment_id,
            at=row["decided_at"],
            when=when(row["decided_at"]),
            card_id=row["card_id"],
            amount=int(row["amount"]),
            payments_now=row["payments_now"],
            times_usual=row.get("times_usual"),
            known_shop=row.get("known_shop"),
            points=row["points"],
            answer=str(row["answer"]),
            decided_by=row["decided_by"],
            asked_instead=(
                row["answer"] == "ask"
                and row["decided_by"] == "model"
                and row["points"] > row["block_above"]
            ),
        )
        with self.lock:
            self.decisions.pop(payment_id, None)
            self.decisions[payment_id] = seen
            self.alone.pop(payment_id, None)
            self._drop(datetime.now(UTC))

    def confirmation(self, row: dict[str, Any]) -> None:
        payment_id = str(row["payment_id"])
        heard = Heard(bool(row["confirmed"]), when(row["answered_at"]))
        with self.lock:
            self.replies.pop(payment_id, None)
            self.replies[payment_id] = heard
            self.alone.pop(payment_id, None)
            if payment_id not in self.decisions:
                self.alone[payment_id] = heard.when
            self._drop(datetime.now(UTC))

    def _drop(self, now: datetime) -> None:
        # Rows arrive nearly in time order, so old ones sit at the front.
        cutoff = now - KEEP
        while self.decisions:
            payment_id, seen = next(iter(self.decisions.items()))
            if seen.when >= cutoff:
                break
            del self.decisions[payment_id]
            self.replies.pop(payment_id, None)
        while self.alone:
            payment_id, moment = next(iter(self.alone.items()))
            if moment >= cutoff:
                break
            del self.alone[payment_id]
            self.replies.pop(payment_id, None)

    def _reply(self, seen: Seen, now: datetime) -> str | None:
        if seen.answer != "ask":
            return None
        found = self.replies.get(seen.payment_id)
        if found is not None:
            return "yes" if found.confirmed else "no"
        if now - seen.when < WAIT:
            return "waiting"
        return "no"

    def summary(self, now: datetime) -> dict[str, Any]:
        with self.lock:
            self._drop(now)
            totals = {
                "payments": 0,
                "pass": 0,
                "ask": 0,
                "block": 0,
                "confirmed": 0,
                "not_confirmed": 0,
                "waiting": 0,
                "by_rule": 0,
                "amount_block": 0,
                "amount_not_confirmed": 0,
            }
            for seen in self.decisions.values():
                reply = self._reply(seen, now)
                totals["payments"] += 1
                totals[seen.answer] += 1
                if seen.decided_by == "rule":
                    totals["by_rule"] += 1
                if seen.answer == "block":
                    totals["amount_block"] += seen.amount
                if reply == "yes":
                    totals["confirmed"] += 1
                elif reply == "waiting":
                    totals["waiting"] += 1
                elif reply == "no":
                    totals["not_confirmed"] += 1
                    totals["amount_not_confirmed"] += seen.amount
            unusual = (s for s in self.decisions.values() if s.answer != "pass")
            return {
                "totals": totals,
                "last": self._newest(self.decisions.values(), now),
                "asked_or_blocked": self._newest(unusual, now),
            }

    def _newest(self, rows: Iterable[Seen], now: datetime) -> list[dict[str, Any]]:
        return [
            {
                "at": seen.at,
                "card_id": seen.card_id,
                "amount": seen.amount,
                "payments_now": seen.payments_now,
                "times_usual": seen.times_usual,
                "known_shop": seen.known_shop,
                "points": seen.points,
                "answer": seen.answer,
                "decided_by": seen.decided_by,
                "asked_instead": seen.asked_instead,
                "reply": self._reply(seen, now),
            }
            for seen in heapq.nlargest(LAST, rows, key=lambda seen: seen.when)
        ]


def brokers() -> str:
    value = os.environ.get("KAFKA")
    if not value:
        raise RuntimeError("KAFKA is missing")
    return value


def assigned(consumer: Consumer, since_ms: int) -> list[TopicPartition]:
    wanted: list[TopicPartition] = []
    for topic in ("decisions", "confirmations"):
        found = consumer.list_topics(topic, timeout=15).topics.get(topic)
        if found is None or found.error is not None:
            raise RuntimeError(f"topic {topic} is missing")
        for partition in found.partitions:
            wanted.append(TopicPartition(topic, partition, since_ms))
    ready: list[TopicPartition] = []
    for place in consumer.offsets_for_times(wanted, timeout=15):
        offset = place.offset
        if offset < 0:
            _, offset = consumer.get_watermark_offsets(place, timeout=15)
        ready.append(TopicPartition(place.topic, place.partition, offset))
    return ready


def follow(consumer: Consumer, recent: Recent) -> None:
    while True:
        message = consumer.poll(1.0)
        if message is None:
            continue
        error = message.error()
        if error is not None:
            if error.code() == KafkaError._PARTITION_EOF:
                continue
            raise RuntimeError(error)
        payload = message.value()
        if payload is None:
            raise RuntimeError("Kafka message has no value")
        row = json.loads(payload)
        if message.topic() == "decisions":
            recent.decision(row)
        else:
            recent.confirmation(row)


def watch(recent: Recent) -> None:
    def loop() -> None:
        while True:
            consumer: Consumer | None = None
            try:
                # Each pod reads every partition, so both pages can show the same day.
                consumer = Consumer(
                    {
                        "bootstrap.servers": brokers(),
                        "group.id": uuid.uuid4().hex,
                        "enable.auto.commit": False,
                    }
                )
                since = datetime.now(UTC) - KEEP
                since_ms = int(since.timestamp() * 1000)
                consumer.assign(assigned(consumer, since_ms))
                follow(consumer, recent)
            except Exception as error:
                log.warning("recent: %s", error)
                recent.clear()
                time.sleep(5)
            finally:
                if consumer is not None:
                    try:
                        consumer.close()
                    except Exception as error:
                        log.warning("recent close: %s", error)

    threading.Thread(target=loop, daemon=True).start()
