import json
from collections.abc import Mapping
from datetime import date
from io import BytesIO
from typing import Any
from urllib.parse import urlsplit

import boto3
import pandas as pd

BUCKET = "fraud-lake"


def read_bytes(address: str) -> bytes:
    path = urlsplit(address)
    if path.scheme != "s3" or not path.netloc:
        raise ValueError(f"Expected an S3 address, got {address}.")
    response = boto3.client("s3").get_object(Bucket=path.netloc, Key=path.path[1:])
    with response["Body"] as body:
        return bytes(body.read())


def write(night: date, name: str, body: bytes) -> None:
    boto3.client("s3").put_object(
        Bucket=BUCKET, Key=f"nightly/{night}/{name}", Body=body
    )


def read(night: date, name: str) -> bytes:
    return read_bytes(f"s3://{BUCKET}/nightly/{night}/{name}")


def write_table(night: date, name: str, table: pd.DataFrame) -> None:
    write(night, name, table.to_parquet(index=False))


def read_table(night: date, name: str) -> pd.DataFrame:
    return pd.read_parquet(BytesIO(read(night, name)))


def write_json(night: date, name: str, values: Mapping[str, object]) -> None:
    write(night, name, json.dumps(values).encode())


def read_json(night: date, name: str) -> dict[str, Any]:
    values: dict[str, Any] = json.loads(read(night, name))
    return values
