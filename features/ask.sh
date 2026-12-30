#!/usr/bin/env bash
# What Feast answers for one card: the newest numbers (DynamoDB), or those known at a moment (S3).
#   ./features/ask.sh c01901
#   ./features/ask.sh c01901 '2026-12-30 12:20' '2026-12-30 15:00'
set -euo pipefail

cd "$(dirname "$0")"

export AWS_ENDPOINT_URL=http://localhost:4566
export PYICEBERG_CATALOG__FRAUD__S3__ENDPOINT=$AWS_ENDPOINT_URL
export AWS_ACCESS_KEY_ID=test
export AWS_SECRET_ACCESS_KEY=test
export AWS_REGION=us-east-1
export AWS_CONFIG_FILE=/dev/null
export AWS_SHARED_CREDENTIALS_FILE=/dev/null

if [ -z "${UV_PROJECT_ENVIRONMENT:-}" ]; then
  export UV_PROJECT_ENVIRONMENT="$HOME/.venvs/fraud-features"
fi

exec uv run --frozen --quiet python ask.py "$@"
