from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from airflow.sdk import DAG
from pods import pod

with DAG(
    "compact",
    schedule="0 3 * * *",
    start_date=datetime(2027, 1, 1, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")),
    catchup=False,
    max_active_runs=1,
    # A cluster built anew would otherwise wait for someone to switch the DAG on.
    is_paused_upon_creation=False,
    max_active_tasks=1,
    tags=["lake"],
    default_args={
        "retries": 1,
        "retry_delay": timedelta(minutes=1),
        "execution_timeout": timedelta(minutes=20),
    },
    doc_md=(
        "Cứ 5 phút, Flink ghi một file nhỏ vào mỗi bảng. "
        "Mỗi đêm, gom các file nhỏ thành một file lớn và bỏ các phiên bản cũ hơn 7 ngày. "
        "Luôn giữ 100 phiên bản mới nhất để Flink biết đã ghi đến đâu."
    ),
) as dag:
    for name in ("payments", "card_1h", "complaints", "decisions", "confirmations"):
        pod(
            name,
            [f"fraud.{name}"],
            f"Gom các file nhỏ của bảng fraud.{name} thành một file lớn và bỏ các phiên bản cũ hơn 7 ngày.",
            image="{{ var.value.streaming_image }}",
            command="/opt/flink/bin/compact",
            config_map="compact",
            user=9999,
            memory_limit="1536Mi",
        )
