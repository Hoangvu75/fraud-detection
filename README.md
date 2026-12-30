# Real-time card fraud detection

Decides within about 0.1 seconds whether a card payment goes through, is blocked, or is checked by a person.
Kafka, Flink, Feast, Airflow and SageMaker run on one computer, on an emulated AWS ([Floci](https://github.com/floci-io/floci)).

> **Status:** Phase 0 is done: every tool has run once, together, in about 4.4 GB of memory. Next is the simulator.
> The [plan](docs/PLAN.md) and the [results of the trial](docs/notes/trial.md) are in Vietnamese.
>
> A learning project. The payments are simulated, so its scores say nothing about real fraud.
