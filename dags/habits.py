from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from airflow.sdk import DAG
from pods import NIGHT, step

with DAG(
    "habits",
    schedule="15 0 * * *",
    start_date=datetime(2027, 1, 2, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    tags=["features"],
    default_args={
        "retries": 1,
        "retry_delay": timedelta(minutes=1),
        "execution_timeout": timedelta(minutes=20),
    },
    doc_md="Mỗi đêm đếm thói quen 30 ngày của từng thẻ rồi chép số mới nhất vào kho online.",
) as dag:
    count = step(
        "count",
        ["habits.py", "count", NIGHT],
        "Đếm số lần, tổng tiền và cửa hàng của 30 ngày trước, cho mọi đêm còn thiếu.",
        retries=6,
        retry_delay=timedelta(minutes=5),
    )
    copy = step(
        "copy",
        ["habits.py", "copy", NIGHT],
        "Chép thói quen của đêm này sang DynamoDB nếu chưa có đêm mới hơn.",
    )
    count >> copy
