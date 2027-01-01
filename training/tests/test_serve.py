import asyncio
import importlib.machinery
import importlib.util
import json
import math
import socket
import threading
import time
from pathlib import Path
from typing import Any
from unittest.mock import patch

import lightgbm as lgb
import pandas as pd
import uvicorn
from starlette.requests import Request
from starlette.responses import PlainTextResponse

SERVE = Path(__file__).resolve().parent.parent / "serve"


def booster(names: list[str]) -> lgb.Booster:
    table = pd.DataFrame({name: [1.0, 2.0, 3.0, 4.0] for name in names})
    return lgb.train(
        {
            "objective": "binary",
            "min_data_in_leaf": 1,
            "num_threads": 1,
            "verbosity": -1,
        },
        lgb.Dataset(table, [0, 0, 1, 1]),
        num_boost_round=1,
    )


def load(names: list[str]) -> tuple[Any, list[Any]]:
    model = booster(names)
    with patch("lightgbm.Booster", return_value=model):
        loader = importlib.machinery.SourceFileLoader("serve_under_test", str(SERVE))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec is not None
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
    seen: list[Any] = []
    predict = model.predict

    def spy(rows: Any) -> Any:
        seen.append(rows)
        return predict(rows)

    module.model.predict = spy
    return module, seen


def request(body: dict[str, Any]) -> Request:
    payload = json.dumps(body).encode()

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": payload, "more_body": False}

    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/invocations",
            "raw_path": b"/invocations",
            "query_string": b"",
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode()),
            ],
            "client": ("test", 80),
            "server": ("test", 80),
        },
        receive,
    )


def invoke(module: Any, body: dict[str, Any]) -> Any:
    return asyncio.run(module.invocations(request(body)))


def test_request_without_names_keeps_the_old_width_check() -> None:
    module, _seen = load(["payments_now", "amount_now", "amount"])
    answer = invoke(module, {"rows": [[3, 360_000, 60_000]]})
    assert answer["scores"][0] >= 0
    refused = invoke(module, {"rows": [[3, 360_000]]})
    assert isinstance(refused, PlainTextResponse)
    assert refused.status_code == 400
    assert refused.body == b"expected 3 columns, got 2"


def test_named_request_uses_the_model_columns_and_ignores_the_rest() -> None:
    module, seen = load(["payments_now", "amount_now", "amount"])
    invoke(
        module,
        {
            "columns": [
                "known_shop",
                "amount",
                "times_usual",
                "payments_now",
                "amount_now",
            ],
            "rows": [[1, 60_000, 2.4, 3, 360_000]],
        },
    )
    assert seen == [[[3, 360_000, 60_000]]]


def test_json_null_is_a_missing_number() -> None:
    module, seen = load(
        ["payments_now", "amount_now", "amount", "times_usual", "known_shop"]
    )
    invoke(
        module,
        {
            "columns": [
                "payments_now",
                "amount_now",
                "amount",
                "times_usual",
                "known_shop",
            ],
            "rows": [[3, 360_000, 60_000, None, 0]],
        },
    )
    row = seen[0][0]
    assert row[:3] == [3, 360_000, 60_000]
    assert math.isnan(row[3])
    assert row[4] == 0


def test_missing_needed_column_is_refused() -> None:
    module, _seen = load(
        ["payments_now", "amount_now", "amount", "times_usual", "known_shop"]
    )
    refused = invoke(
        module,
        {
            "columns": ["payments_now", "amount_now", "amount"],
            "rows": [[3, 360_000, 60_000]],
        },
    )
    assert isinstance(refused, PlainTextResponse)
    assert refused.status_code == 400
    assert b"times_usual" in refused.body


def test_body_survives_the_offer_of_http2() -> None:
    module, _ = load(["payments_now"])
    with patch.object(uvicorn, "run") as run:
        module.main()
    settings = {**run.call_args.kwargs, "host": "127.0.0.1", "port": 0}
    server = uvicorn.Server(uvicorn.Config(module.app, **settings))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    until = time.monotonic() + 10
    while not server.started and time.monotonic() < until:
        time.sleep(0.05)
    port = server.servers[0].sockets[0].getsockname()[1]
    body = b'{"rows": [[1]]}'
    # The Java client of Floci sends these headers with every request.
    head = (
        "POST /invocations HTTP/1.1\r\nHost: model\r\n"
        "Connection: Upgrade, HTTP2-Settings\r\nUpgrade: h2c\r\n"
        "HTTP2-Settings: AAMAAABkAAQAoAAAAAIAAAAA\r\n"
        f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
    )
    with socket.create_connection(("127.0.0.1", port), timeout=10) as client:
        client.sendall(head.encode() + body)
        answer = client.recv(4096).decode()
    server.should_exit = True
    thread.join(timeout=10)
    assert answer.startswith("HTTP/1.1 200")
