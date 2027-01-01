from datetime import timedelta

from airflow.providers.cncf.kubernetes.operators.pod import KubernetesPodOperator
from kubernetes.client import models as k8s

NIGHT = "{{ logical_date.in_timezone('Asia/Ho_Chi_Minh').to_date_string() }}"
IMAGE = "{{ var.value.training_image }}"


def step(
    name: str,
    arguments: list[str],
    doc: str,
    retries: int | None = None,
    retry_delay: timedelta | None = None,
) -> KubernetesPodOperator:
    operator = pod(
        name,
        arguments,
        doc,
        image=IMAGE,
        command="python",
        config_map="training",
        user=1000,
        memory_limit="2Gi",
        retries=(0 if name == "check" else 1) if retries is None else retries,
        gitops_key=name == "propose",
    )
    if retry_delay is not None:
        operator.retry_delay = retry_delay
    return operator


def pod(
    name: str,
    arguments: list[str],
    doc: str,
    *,
    image: str,
    command: str,
    config_map: str,
    user: int,
    memory_limit: str,
    retries: int = 1,
    gitops_key: bool = False,
) -> KubernetesPodOperator:
    volumes = [k8s.V1Volume(name="tmp", empty_dir=k8s.V1EmptyDirVolumeSource())]
    mounts = [k8s.V1VolumeMount(name="tmp", mount_path="/tmp")]
    if gitops_key:
        # OpenSSH accepts a root-owned key with mode 0440, so fsGroup can grant the pod read access.
        key = k8s.V1SecretVolumeSource(secret_name="gitops-key", default_mode=0o440)
        volumes.append(k8s.V1Volume(name="gitops-key", secret=key))
        mounts.append(
            k8s.V1VolumeMount(name="gitops-key", mount_path="/key", read_only=True)
        )
    return KubernetesPodOperator(
        task_id=name,
        doc_md=doc,
        retries=retries,
        namespace="airflow",
        image=image,
        cmds=[command],
        arguments=arguments,
        env_from=[
            k8s.V1EnvFromSource(
                config_map_ref=k8s.V1ConfigMapEnvSource(name=config_map)
            )
        ],
        automount_service_account_token=False,
        security_context=k8s.V1PodSecurityContext(
            run_as_user=user,
            run_as_group=user,
            fs_group=user if gitops_key else None,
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
            requests={"cpu": "100m", "memory": "1Gi"}, limits={"memory": memory_limit}
        ),
        startup_timeout_seconds=600,
        get_logs=True,
    )
