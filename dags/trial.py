from airflow.sdk import dag, task


@dag(schedule=None)
def trial() -> None:
    @task
    def count() -> None:
        import os

        import pyarrow.parquet as pq
        from pyarrow import fs

        # PyArrow does not always read AWS_ENDPOINT_URL, and this trial talks to Floci.
        filesystem = fs.S3FileSystem(
            endpoint_override=os.environ["AWS_ENDPOINT_URL"],
            region=os.environ["AWS_REGION"],
        )
        rows = pq.read_metadata(
            "fraud-lake/trial/train.parquet", filesystem=filesystem
        ).num_rows
        if rows < 1000:
            raise ValueError(f"train.parquet has {rows} rows, fewer than 1000")

    @task
    def train() -> None:
        import time
        from datetime import UTC, datetime

        import boto3
        from airflow.sdk import Variable

        client = boto3.client("sagemaker")
        name = "trial-" + datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        client.create_training_job(
            TrainingJobName=name,
            RoleArn="arn:aws:iam::000000000000:role/fraud-training",
            AlgorithmSpecification={
                "TrainingImage": Variable.get("training_image"),
                "TrainingInputMode": "File",
            },
            InputDataConfig=[
                {
                    "ChannelName": "train",
                    "DataSource": {
                        "S3DataSource": {
                            "S3DataType": "S3Prefix",
                            "S3Uri": "s3://fraud-lake/trial/train.parquet",
                        }
                    },
                }
            ],
            OutputDataConfig={"S3OutputPath": "s3://fraud-lake/trial"},
            ResourceConfig={
                "InstanceType": "ml.m5.large",
                "InstanceCount": 1,
                "VolumeSizeInGB": 5,
            },
        )
        while True:
            description = client.describe_training_job(TrainingJobName=name)
            status = description["TrainingJobStatus"]
            if status == "Completed":
                return
            if status in {"Failed", "Stopped"}:
                raise RuntimeError(description["FailureReason"])
            time.sleep(5)

    count() >> train()


trial()
