# Real-time card fraud detection

Decides within about 0.1 seconds whether a card payment goes through, needs a confirmation from the card holder, or is blocked.
Kafka, Flink, Feast, Airflow and SageMaker run on one computer, on an emulated AWS ([Floci](https://github.com/floci-io/floci)).

> **Status:** payments flow by themselves: a simulator sends about 10,000 a day, 9 in every 1,000 are fraud, and
> Flink counts them within seconds. The first model catches 2.6 times as many frauds as the rule "block above
> 5 million VND", with fewer honest customers blocked. Since 1 January 2027 every
> payment asks it, and gets its answer in about 20 ms: pass, ask the card holder, or block.
> Every night Airflow trains a new model and compares it with the running one on the same exam. If it loses at least 3% less money, a pull request proposes it. None has replaced the first one yet.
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

First the platform and the cluster, with the scripts of the other two repositories. The live flow starts by itself
on the cluster, from 30 December 2026. What came before is loaded once, with [uv](https://docs.astral.sh/uv/):

```sh
./history.sh
```

The tables are at <http://dbx.localhost>, under `S3: Iceberg`. All pages, and how to log in, are in
[docs/notes/pages.md](docs/notes/pages.md).
