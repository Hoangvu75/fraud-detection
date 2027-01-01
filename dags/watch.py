import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from airflow.sdk import DAG, task
from airflow.sdk.exceptions import AirflowFailException, AirflowSkipException
from pods import NIGHT, step

with DAG(
    "watch",
    schedule="0 1 * * *",
    start_date=datetime(2027, 1, 2, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")),
    catchup=False,
    max_active_runs=1,
    is_paused_upon_creation=False,
    tags=["training"],
    default_args={
        "retries": 1,
        "retry_delay": timedelta(minutes=1),
        "execution_timeout": timedelta(minutes=20),
    },
    doc_md="Báo sớm khi có dấu hiệu gian lận tăng, trước khi nhận đủ khiếu nại.",
) as dag:
    look = step(
        "look",
        ["watch.py", NIGHT],
        "Tính hai tỉ lệ trong 60 ngày qua và ghi biểu đồ vào MLflow.",
    )

    @task
    def listen(night: str, name: str, subject: str) -> None:
        import boto3

        response = boto3.client("s3").get_object(
            Bucket="fraud-lake", Key=f"nightly/{night}/watch.json"
        )
        with response["Body"] as body:
            result = json.load(body)[name]
        if result["ring"] is None:
            reason = (
                "ngày cuối chưa có số liệu"
                if result["rate"] is None
                else "chưa đủ ngày để so sánh"
            )
            raise AirflowSkipException(f"{subject}: {reason}.")
        usual = f"{result['usual']:.2f}".replace(".", ",")
        week = f"{result['week']:.2f}".replace(".", ",")
        if result["ring"]:
            raise AirflowFailException(
                f"{subject} tăng từ {usual} lên {week} trên 1.000 lần quẹt; "
                "đây là dấu hiệu gian lận tăng, không phải lỗi chương trình."
            )
        print(
            f"{subject} bình thường: {week} trên 1.000 lần quẹt trong 7 ngày gần nhất, "
            f"so với mức thường ngày là {usual}."
        )

    for name, subject in (
        ("not_me", "Số lần chủ thẻ nói “không phải tôi”"),
        ("early_complaints", "Số khiếu nại về trong 10 ngày"),
    ):
        look >> listen.override(
            task_id=name, doc_md=f"{subject} có tăng bất thường không?"
        )(NIGHT, name, subject)
