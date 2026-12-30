import statistics
import sys
import time
from pathlib import Path

from feast import FeatureStore


def main() -> None:
    card_id = sys.argv[1]
    store = FeatureStore(repo_path=str(Path(__file__).resolve().parent))
    features = ["card_1h:payments_1h", "card_1h:amount_1h"]
    entity_rows = [{"card_id": card_id}]
    durations_ms: list[float] = []
    result: dict[str, list[object]] = {}
    for _ in range(50):
        started = time.perf_counter()
        result = store.get_online_features(
            features=features, entity_rows=entity_rows
        ).to_dict()
        durations_ms.append((time.perf_counter() - started) * 1000)
    print(result)
    print(statistics.median(durations_ms))


if __name__ == "__main__":
    main()
