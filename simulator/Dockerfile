FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS build

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /uvx /bin/

WORKDIR /src
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY fraud.py honest.py people.py script.py settings.py world.py ./
RUN uv run --frozen --no-dev python script.py /script

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

WORKDIR /src
COPY --from=build /src/.venv /src/.venv
COPY --from=build /script /script
COPY live.py customers.py ./

ENV PATH="/src/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV SCRIPT=/script

RUN useradd --uid 1000 --no-create-home --shell /usr/sbin/nologin live \
    && chown -R 1000:1000 /src /script

USER 1000

CMD ["python", "live.py"]
