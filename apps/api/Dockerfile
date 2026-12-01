FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install dependencies first (better layer caching), then the app.
COPY pyproject.toml ./
COPY app ./app
RUN pip install -e .

COPY alembic.ini ./
# TLS CA cert(s) for Managed Postgres. Empty locally (.gitkeep); the deploy
# pipeline drops the provider CA (e.g. Yandex Cloud) here before build.
COPY certs ./certs
# Product-structure config (schema + default example) — read at runtime by the
# config loader for signup/statuses. Bundled into the image (no volume on YC).
COPY config ./config

EXPOSE 8000

# Apply migrations, then serve. Fail fast (`&&`): if migrations don't apply we do
# NOT want to serve against a broken/empty schema. Honour $PORT (Serverless
# Container sets it).
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
