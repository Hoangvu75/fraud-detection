# Real-time card fraud detection

Decides within about 0.1 seconds whether a card payment goes through, needs a confirmation from the card holder, or is blocked.
Kafka, Flink, Feast, Airflow and SageMaker run on one computer, on an emulated AWS ([Floci](https://github.com/floci-io/floci)).

> **Status:** the simulated world exists: 1.2 million payments, 9 frauds in every 1,000. Next is the first model.
> The [plan](docs/PLAN.md) and the [notes](docs/notes/) are in Vietnamese.
>
> A learning project. The payments are simulated, so its scores say nothing about real fraud.

## Repositories

| Repository | Holds |
|---|---|
| this one | Code: simulator, features, training, API, pipelines |
| [fraud-detection-terraform](https://github.com/Hoangvu75/fraud-detection-terraform) | Floci and every AWS resource on it |
| [fraud-detection-gitops](https://github.com/Hoangvu75/fraud-detection-gitops) | What runs on the Kubernetes cluster, synced by Argo CD |

## Start

First the platform and the cluster, with the scripts of the other two repositories. Then, with
[uv](https://docs.astral.sh/uv/):

```sh
source ../fraud-detection-terraform/floci/env.sh
(cd simulator && uv run python history.py --until 2026-12-31)  # writes the simulated history to the lake
```

Its tables are at <http://dbx.localhost>, under `S3: Iceberg`. All pages, and how to log in, are in
[docs/notes/pages.md](docs/notes/pages.md).
