FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /usr/local/bin/

RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 git openssh-client \
    && useradd --uid 1000 --no-create-home training \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY features/pyproject.toml features/card_now.py features/definitions.py features/feature_store.yaml ./features/
COPY training/pyproject.toml training/uv.lock ./training/

WORKDIR /app/training
RUN uv sync --frozen --no-dev

COPY training/*.py training/thresholds.html training/watch.html ./
COPY --chmod=755 training/train training/serve ./

# SageMaker writes /opt/ml as root; Kubernetes sets the pod user.
ENV PATH="/app/training/.venv/bin:/app/training:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FEAST_USAGE=False \
    HOME=/tmp
