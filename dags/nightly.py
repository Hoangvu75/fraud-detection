import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from airflow.providers.amazon.aws.operators.sagemaker import SageMakerTrainingOperator
from airflow.providers.cncf.kubernetes.operators.pod import KubernetesPodOperator, k8s
from airflow.providers.standard.operators.latest_only import LatestOnlyOperator
from airflow.sdk import DAG, task

NIGHT = "{{ logical_date.in_timezone('Asia/Ho_Chi_Minh').to_date_string() }}"
IMAGE = "{{ var.value.training_image }}"
FOLDER = f"s3://fraud-lake/nightly/{NIGHT}"


def step(name: str, arguments: list[str], doc: str) -> KubernetesPodOperator:
    volumes = [k8s.V1Volume(name="tmp", empty_dir=k8s.V1EmptyDirVolumeSource())]
    mounts = [k8s.V1VolumeMount(name="tmp", mount_path="/tmp")]
    if name == "propose":
        # The key belongs to root, so OpenSSH accepts 0440 and fsGroup lets UID 1000 read it.
        key = k8s.V1SecretVolumeSource(secret_name="gitops-key", default_mode=0o440)
        volumes.append(k8s.V1Volume(name="gitops-key", secret=key))
        mounts.append(
            k8s.V1VolumeMount(name="gitops-key", mount_path="/key", read_only=True)
        )
    return KubernetesPodOperator(
        task_id=name,
        doc_md=doc,
        retries=0 if name == "check" else 1,
        namespace="airflow",
        image=IMAGE,
        cmds=["python"],
        arguments=arguments,
        env_from=[
            k8s.V1EnvFromSource(
                config_map_ref=k8s.V1ConfigMapEnvSource(name="training")
            )
        ],
        automount_service_account_token=False,
        security_context=k8s.V1PodSecurityContext(
            run_as_user=1000,
            run_as_group=1000,
            fs_group=1000 if name == "propose" else None,
            run_as_non_root=True,
            seccomp_profile=k8s.V1SeccompProfile(type="RuntimeDefault"),
        ),
        container_security_context=k8s.V1SecurityContext(
            allow_privilege_escalation=False,
            read_only_root_filesystem=True,
            capabilities=k8s.V1Capabilities(drop=["ALL"]),
        ),
        volumes=volumes,
        volume_mounts=mounts,
        container_resources=k8s.V1ResourceRequirements(
            requests={"cpu": "100m", "memory": "1Gi"}, limits={"memory": "2Gi"}
        ),
        startup_timeout_seconds=600,
        get_logs=True,
    )


with DAG(
    "nightly",
    schedule="0 2 * * *",
    start_date=datetime(2026, 12, 20, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh")),
    catchup=False,
    max_active_runs=1,
    tags=["training"],
    default_args={
        "retries": 1,
        "retry_delay": timedelta(minutes=1),
        "execution_timeout": timedelta(minutes=20),
    },
    doc_md="Mỗi đêm học một model mới và cho nó thi. Mỗi lần chạy thuộc về một đêm, và chỉ dùng những gì đã biết tới đêm đó.",
) as dag:
    gather = step(
        "gather",
        ["gather.py", NIGHT],
        "Gom giao dịch và những khiếu nại đã về tới đêm này, rồi cất thành hai bảng: một để học, một để thi.",
    )
    check = step(
        "check",
        ["quality.py", NIGHT],
        "Dừng ở đây nếu dữ liệu lạ: thiếu ngày, số lần quẹt tụt hẳn, hoặc có ngày gần như không có khiếu nại.",
    )
    train = SageMakerTrainingOperator(
        task_id="train",
        doc_md="SageMaker học model từ bảng học.",
        aws_conn_id=None,
        check_interval=5,
        # Printing needs the list of status changes, which the emulator does not return. The log of
        # the job is in CloudWatch, group /aws/sagemaker/TrainingJobs.
        print_log=False,
        # True is the default: a night that runs again would take over its old finished job, and with
        # it a model that never saw the corrected data.
        durable=False,
        config={
            "TrainingJobName": f"fraud-{NIGHT}",
            "RoleArn": "arn:aws:iam::000000000000:role/fraud-training",
            "AlgorithmSpecification": {
                "TrainingImage": IMAGE,
                "TrainingInputMode": "File",
            },
            "InputDataConfig": [
                {
                    "ChannelName": "train",
                    "DataSource": {
                        "S3DataSource": {
                            "S3DataType": "S3Prefix",
                            "S3Uri": f"{FOLDER}/learn/",
                        }
                    },
                }
            ],
            "OutputDataConfig": {"S3OutputPath": f"{FOLDER}/model"},
            "ResourceConfig": {
                "InstanceType": "ml.m5.large",
                "InstanceCount": 1,
                "VolumeSizeInGB": 5,
            },
            "StoppingCondition": {"MaxRuntimeInSeconds": 900},
        },
    )
    exam = step(
        "exam",
        [
            "exam.py",
            NIGHT,
            "{{ ti.xcom_pull(task_ids='train')['Training']['ModelArtifacts']['S3ModelArtifacts'] }}",
        ],
        "Cho model mới và model đang dùng đoán cùng một bảng thi, rồi ghi điểm của cả hai vào MLflow.",
    )

    @task.short_circuit(
        doc_md="So model của đêm này với model đang dùng, trên cùng một đề thi. Đỡ thiệt hại ít nhất 3% thì mới đi tiếp."
    )
    def gate(night: str) -> bool:
        import boto3

        response = boto3.client("s3").get_object(
            Bucket="fraud-lake", Key=f"nightly/{night}/result.json"
        )
        with response["Body"] as body:
            result = json.load(body)
        print(
            f"Thiệt hại: model mới {result['new']['loss_million']:.3f} triệu, "
            f"model đang dùng {result['running']['loss_million']:.3f} triệu; "
            f"mức giảm {result['better_percent']:.2f}%, cần giảm ít nhất 3%."
        )
        return result["worth"]

    latest = LatestOnlyOperator(
        task_id="latest",
        doc_md="Chạy bù đêm cũ thì dừng ở đây: model của đêm cũ không đem ra dùng.",
    )
    propose = step(
        "propose",
        ["propose.py", NIGHT],
        "Đăng ký model vào MLflow rồi đẩy một nhánh lên repo gitops. GitHub mở pull request, bạn duyệt.",
    )
    gather >> check >> train >> exam >> gate(NIGHT) >> latest >> propose
