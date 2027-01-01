#!/usr/bin/env bash
# Loads everything before 30 December 2026 into the lake at once: payments and complaints from the
# simulator, and Flink's counts of them. From that day on, the job on the cluster goes on.
set -euo pipefail
cd "$(dirname "$0")"

# shellcheck source=/dev/null
source ../fraud-detection-terraform/floci/env.sh
(cd simulator && uv run --frozen python history.py --until 2026-12-30)

./streaming/build.sh
image=$(docker build --quiet streaming)
docker run --rm --network fraud \
  --env WAREHOUSE=s3://fraud-lake/warehouse \
  --env LAKE_FROM=1798563600000 \
  --env AWS_ENDPOINT_URL=http://floci:4566 \
  --env AWS_REGION --env AWS_ACCESS_KEY_ID=test --env AWS_SECRET_ACCESS_KEY=test \
  --entrypoint /opt/flink/bin/flink "$image" \
  run -t local -D taskmanager.memory.process.size=1500m -D taskmanager.numberOfTaskSlots=2 \
  -c fraud.RunSql /opt/flink/usrlib/streaming.jar \
  batch lake.sql history_in.sql card_1h.sql history_out.sql

(cd training && uv run --frozen python habits.py count 2026-12-30)
