import json
import logging
import os
import threading
from datetime import UTC, datetime
from typing import Any

from confluent_kafka import Producer

log = logging.getLogger("api")


def millis(moment: datetime) -> str:
    utc = moment.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def compact(body: dict[str, object]) -> bytes:
    return json.dumps(body, separators=(",", ":")).encode()


class Events:
    def __init__(self, producer: Any = None) -> None:
        if producer is None:
            brokers = os.environ.get("KAFKA")
            if not brokers:
                raise RuntimeError("KAFKA is missing")
            # The default partitioner is crc32(key) % count, which the simulator relies on.
            producer = Producer(
                {"bootstrap.servers": brokers, "enable.idempotence": True}
            )
        self.producer = producer
        self.alive = threading.Event()
        self.alive.set()
        self.thread = threading.Thread(target=self._poll, daemon=True)
        self.thread.start()

    def _poll(self) -> None:
        while self.alive.is_set():
            try:
                self.producer.poll(0.1)
            except Exception as error:
                log.warning("kafka poll: %s", error)

    def _send(self, topic: str, card_id: str, payment_id: str, value: bytes) -> None:
        def delivered(error: object, _: object) -> None:
            if error is not None:
                log.warning(
                    "delivery failed topic %s payment_id %s: %s",
                    topic,
                    payment_id,
                    error,
                )

        try:
            self.producer.produce(
                topic, key=card_id.encode(), value=value, on_delivery=delivered
            )
        except Exception as error:
            log.warning("produce payment_id %s: %s", payment_id, error)

    def payment(
        self,
        payment_id: str,
        card_id: str,
        shop_id: str,
        amount: int,
        paid_at: datetime,
    ) -> None:
        self._send(
            "payments",
            card_id,
            payment_id,
            compact(
                {
                    "payment_id": payment_id,
                    "card_id": card_id,
                    "shop_id": shop_id,
                    "amount": amount,
                    "paid_at": millis(paid_at),
                }
            ),
        )

    def decision(
        self,
        payment_id: str,
        card_id: str,
        decided_at: datetime,
        answer: str,
        decided_by: str,
        why_rule: str | None,
        payments_now: int | None,
        amount_now: int | None,
        amount: int,
        points: float | None,
        model_version: str,
        ask_above: float,
        block_above: float,
        total_ms: int,
        ask_one_in: int,
        times_usual: float | None,
        known_shop: int | None,
    ) -> None:
        self._send(
            "decisions",
            card_id,
            payment_id,
            compact(
                {
                    "payment_id": payment_id,
                    "card_id": card_id,
                    "decided_at": millis(decided_at),
                    "answer": answer,
                    "decided_by": decided_by,
                    "why_rule": why_rule,
                    "payments_now": payments_now,
                    "amount_now": amount_now,
                    "amount": amount,
                    "points": points,
                    "model_version": model_version,
                    "ask_above": ask_above,
                    "block_above": block_above,
                    "total_ms": total_ms,
                    "ask_one_in": (ask_one_in or None)
                    if decided_by == "model"
                    else None,
                    "times_usual": times_usual,
                    "known_shop": known_shop,
                }
            ),
        )

    def confirmation(
        self,
        payment_id: str,
        card_id: str,
        confirmed: bool,
        answered_at: datetime,
    ) -> None:
        self._send(
            "confirmations",
            card_id,
            payment_id,
            compact(
                {
                    "payment_id": payment_id,
                    "card_id": card_id,
                    "confirmed": confirmed,
                    "answered_at": millis(answered_at),
                }
            ),
        )

    def close(self) -> None:
        self.alive.clear()
        self.thread.join(timeout=2)
        self.producer.flush(10)
