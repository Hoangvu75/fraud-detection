FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /usr/local/bin/

WORKDIR /app

COPY features/pyproject.toml features/uv.lock ./features/
COPY features/card_now.py features/definitions.py features/feature_store.yaml ./features/
COPY api/pyproject.toml api/uv.lock ./api/

WORKDIR /app/api
RUN uv sync --frozen --no-dev --no-install-project

COPY api/decide.py api/app.py api/events.py api/recent.py api/page.html ./

ENV PATH="/app/api/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FEAST_USAGE=False \
    HOME=/tmp

RUN useradd --uid 1000 --no-create-home --home-dir /tmp --shell /usr/sbin/nologin app
USER 1000

EXPOSE 8000

CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
