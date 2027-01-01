import json
import logging
import math
import os
import threading
import time
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as Late
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from card_now import Stored, look_up, numbers, open_store
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import AwareDatetime, BaseModel, Field, model_validator

from decide import Limits, Rule, ask_instead, by_points, by_rule
from events import Events
from recent import Recent, watch

STORE_SECONDS = 0.05
MODEL_SECONDS = 0.05
# A call that passed its limit still holds a worker until the library returns. Each pool
# takes a free slot or gives up at once, so hung calls cannot queue healthy requests.
WORKERS = 8
TYPED_SHOP = "typed"
log = logging.getLogger("api")
if not log.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False
ModelCall = Callable[[Mapping[str, int | float | None]], object]


class Calls:
    def __init__(self) -> None:
        self.pool = ThreadPoolExecutor(max_workers=WORKERS)
        self.slots = threading.BoundedSemaphore(WORKERS)

    def run(self, seconds: float, work: Callable[[], Any]) -> Any:
        if not self.slots.acquire(blocking=False):
            raise TimeoutError("no free worker")
        future: Future[Any] = self.pool.submit(work)

        def release(_: Future[Any]) -> None:
            self.slots.release()

        future.add_done_callback(release)
        try:
            return future.result(timeout=seconds)
        except Late as error:
            raise TimeoutError("late") from error


class DecideIn(BaseModel):
    payment_id: str = Field(min_length=1, max_length=40)
    card_id: str = Field(min_length=1, max_length=40)
    shop_id: str = Field(min_length=1, max_length=40)
    amount: int = Field(gt=0, le=10_000_000_000)
    paid_at: AwareDatetime


class ConfirmIn(BaseModel):
    payment_id: str = Field(min_length=1, max_length=40)
    card_id: str = Field(min_length=1, max_length=40)
    confirmed: bool


class TryIn(BaseModel):
    card_id: str | None = Field(default=None, min_length=1, max_length=40)
    shop_id: str | None = Field(default=None, min_length=1, max_length=40)
    payments_1h: int | None = Field(default=None, ge=0, le=1000)
    amount_1h: int | None = Field(default=None, ge=0)
    amount: int = Field(gt=0, le=10_000_000_000)
    usual_amount: int | None = Field(default=None, gt=0, le=10_000_000_000)
    known_shop: bool = False

    @model_validator(mode="after")
    def card_or_counts(self) -> "TryIn":
        counts = self.payments_1h is not None or self.amount_1h is not None
        if self.card_id is not None and counts:
            raise ValueError("card_id or the counts, not both")
        if self.card_id is None and (
            self.payments_1h is None or self.amount_1h is None
        ):
            raise ValueError("card_id or both counts")
        return self


def read_settings() -> tuple[str, str, Limits, Rule]:
    return (
        os.environ["MODEL_ENDPOINT"],
        os.environ["MODEL_VERSION"],
        Limits(
            float(os.environ["ASK_ABOVE"]),
            float(os.environ["BLOCK_ABOVE"]),
            int(os.environ["ASK_ONE_IN"]),
        ),
        Rule(int(os.environ["RULE_AMOUNT"]), int(os.environ["RULE_PAYMENTS"])),
    )


def usable(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    points = float(value)
    if not math.isfinite(points) or points < 0 or points > 1:
        return None
    return points


def number_or_none(value: object) -> float | None:
    if not isinstance(value, int | float) or isinstance(value, bool):
        return None
    number = float(value)
    if math.isnan(number):
        return None
    return number


def sagemaker_call(endpoint: str) -> ModelCall:
    client = boto3.client(
        "sagemaker-runtime",
        config=Config(
            connect_timeout=MODEL_SECONDS,
            read_timeout=MODEL_SECONDS,
            retries={"total_max_attempts": 1},
        ),
    )

    def call(figures: Mapping[str, int | float | None]) -> object:
        names = list(figures)
        answer = client.invoke_endpoint(
            EndpointName=endpoint,
            ContentType="application/json",
            Body=json.dumps(
                {"columns": names, "rows": [[figures[name] for name in names]]}
            ),
        )
        body = json.loads(answer["Body"].read())
        scores = body["scores"]
        return scores[0]

    return call


def refresh_later(store: Any) -> None:
    registry = getattr(store, "registry", None)
    if registry is None or not hasattr(registry, "cached_registry_proto_ttl"):
        return
    # Feast 0.69 keeps an S3 registry for cache_ttl_seconds, then the next online read
    # downloads it again. TTL 0 never expires, and this thread reloads it in the background.
    every = registry.cached_registry_proto_ttl.total_seconds() or 600
    registry.cached_registry_proto_ttl = timedelta(0)

    def loop() -> None:
        while True:
            time.sleep(every)
            try:
                store.refresh_registry()
            except Exception as error:
                log.warning("registry refresh failed: %s", error)

    threading.Thread(target=loop, daemon=True).start()


def stored_json(found: Stored | None) -> dict[str, Any] | None:
    if found is None:
        return None
    counted = None if found.counted_at is None else found.counted_at.isoformat()
    habits = None if found.habits_at is None else found.habits_at.isoformat()
    shops = None if found.shops_30d is None else len(found.shops_30d)
    return {
        "payments_1h": found.payments_1h,
        "amount_1h": found.amount_1h,
        "counted_at": counted,
        "expired": found.expired,
        "payments_30d": found.payments_30d,
        "amount_30d": found.amount_30d,
        "shops_30d": shops,
        "habits_at": habits,
    }


def typed_store(body: TryIn) -> Stored:
    return Stored(
        body.payments_1h,
        body.amount_1h,
        counted_at=None,
        expired=False,
        payments_30d=None if body.usual_amount is None else 1,
        amount_30d=body.usual_amount,
        shops_30d=(TYPED_SHOP,) if body.known_shop else None,
        habits_at=None,
    )


def create_app(
    store: Any = None,
    model: ModelCall | None = None,
    events: Any = None,
    recent: Any = None,
    endpoint: str | None = None,
    version: str | None = None,
    limits: Limits | None = None,
    rule: Rule | None = None,
) -> FastAPI:
    if endpoint is None or version is None or limits is None or rule is None:
        endpoint, version, limits, rule = read_settings()
    state: dict[str, Any] = {
        "store": store,
        "model": model,
        "events": events,
        "recent": recent,
        "ready": False,
    }
    store_calls = Calls()
    model_calls = Calls()

    def both_answer() -> bool:
        try:
            look_up(state["store"], "c0", datetime.now(UTC))
            return (
                usable(
                    state["model"](
                        {
                            "payments_now": 1,
                            "amount_now": 1,
                            "amount": 1,
                            "times_usual": None,
                            "known_shop": 0,
                        }
                    )
                )
                is not None
            )
        except Exception as error:
            log.warning("not ready: %s", error)
            return False

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> Any:
        # A failure here ends the process, and Kubernetes starts it again
        if state["store"] is None:
            state["store"] = open_store()
            refresh_later(state["store"])
        if state["model"] is None:
            state["model"] = sagemaker_call(endpoint)
        if state["events"] is None:
            state["events"] = Events()
        if state["recent"] is None:
            fresh = Recent()
            state["recent"] = fresh
            watch(fresh)
        state["ready"] = both_answer()
        yield
        state["events"].close()

    app = FastAPI(lifespan=lifespan)

    def decide(
        found: Stored | None,
        amount: int,
        card_id: str | None,
        store_ms: int,
        shop_id: str | None = None,
        payment_id: str | None = None,
    ) -> dict[str, Any]:
        started = time.perf_counter()
        row = None if found is None else numbers(found, amount, shop_id).iloc[0]
        figures: dict[str, int | float | None] | None = None
        if row is not None:
            figures = {
                "payments_now": int(row["payments_now"]),
                "amount_now": int(row["amount_now"]),
                "amount": int(row["amount"]),
                "times_usual": number_or_none(row["times_usual"]),
                "known_shop": int(row["known_shop"]),
            }
        points: float | None = None
        model_ms = 0
        why: str | None = "store" if found is None else None
        if figures is not None:
            model_started = time.perf_counter()
            try:
                raw = model_calls.run(
                    MODEL_SECONDS,
                    lambda: state["model"](figures),
                )
                points = usable(raw)
            except Exception as error:
                log.warning("model: %s", error)
            model_ms = round((time.perf_counter() - model_started) * 1000)
            if points is None:
                why = "model"
        asked_instead = False
        if points is None:
            counted = None if figures is None else figures["payments_now"]
            payments_now = counted if isinstance(counted, int) else None
            answer = by_rule(amount, payments_now, rule)
            decided = "rule"
        else:
            answer = by_points(points, limits)
            decided = "model"
            if answer == "block" and payment_id is not None:
                asked_instead = ask_instead(payment_id, limits.ask_one_in)
                if asked_instead:
                    answer = "ask"
        body = {
            "answer": answer,
            "asked_instead": asked_instead,
            "decided_by": decided,
            "why_rule": why,
            "stored": stored_json(found),
            "numbers": figures,
            "points": points,
            "limits": {
                "ask_above": limits.ask_above,
                "block_above": limits.block_above,
            },
            "rule": {
                "amount": rule.ask_above_amount,
                "payments": rule.ask_from_payments,
            },
            "model_version": version,
            "milliseconds": {
                "store": store_ms,
                "model": model_ms,
                "total": store_ms + round((time.perf_counter() - started) * 1000),
            },
        }
        log.info(
            json.dumps(
                {**body, "card_id": None if card_id is None else card_id[-2:]},
                default=str,
            )
        )
        return body

    def lookup_card(card_id: str, paid_at: datetime) -> tuple[Stored | None, int]:
        started = time.perf_counter()
        found: Stored | None = None
        try:
            found = store_calls.run(
                STORE_SECONDS,
                lambda: look_up(state["store"], card_id, paid_at),
            )
        except Exception as error:
            log.warning("store: %s", error)
        return found, round((time.perf_counter() - started) * 1000)

    @app.get("/", response_class=HTMLResponse)
    def page() -> str:
        return Path(__file__).with_name("page.html").read_text()

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz() -> JSONResponse:
        # Only the first time: a new model gets no payments before it answers. Later the pod stays
        # ready without a model, because then the rule has to answer.
        state["ready"] = state["ready"] or both_answer()
        if state["ready"]:
            return JSONResponse({"status": "ready"})
        return JSONResponse({"status": "waiting for the model"}, status_code=503)

    @app.get("/recent")
    def recent_page() -> dict[str, Any]:
        summary: dict[str, Any] = state["recent"].summary(datetime.now(UTC))
        return summary

    @app.post("/decide")
    def decide_card(body: DecideIn) -> dict[str, Any]:
        found, store_ms = lookup_card(body.card_id, body.paid_at)
        answer = decide(
            found,
            body.amount,
            body.card_id,
            store_ms,
            body.shop_id,
            body.payment_id,
        )
        figures = answer["numbers"]
        state["events"].payment(
            body.payment_id,
            body.card_id,
            body.shop_id,
            body.amount,
            body.paid_at,
        )
        state["events"].decision(
            body.payment_id,
            body.card_id,
            datetime.now(UTC),
            answer["answer"],
            answer["decided_by"],
            answer["why_rule"],
            None if figures is None else figures["payments_now"],
            None if figures is None else figures["amount_now"],
            body.amount,
            answer["points"],
            answer["model_version"],
            limits.ask_above,
            limits.block_above,
            answer["milliseconds"]["total"],
            limits.ask_one_in,
            None if figures is None else figures["times_usual"],
            None if figures is None else figures["known_shop"],
        )
        return answer

    @app.post("/confirm")
    def confirm(body: ConfirmIn) -> dict[str, Any]:
        state["events"].confirmation(
            body.payment_id,
            body.card_id,
            body.confirmed,
            datetime.now(UTC),
        )
        return {}

    @app.post("/try")
    def decide_typed(body: TryIn) -> dict[str, Any]:
        if body.card_id is not None:
            found, store_ms = lookup_card(body.card_id, datetime.now(UTC))
            return decide(found, body.amount, body.card_id, store_ms, body.shop_id)
        return decide(typed_store(body), body.amount, None, 0, TYPED_SHOP)

    return app


app = create_app()
