# syntax=docker/dockerfile:1

FROM python:3.14.10-slim-trixie AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MPLBACKEND=Agg \
    MPLCONFIGDIR=/tmp/matplotlib \
    FASTEMBED_CACHE_PATH=/cache \
    HF_HOME=/cache/huggingface

RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /cache \
    && chown app:app /cache

WORKDIR /app

COPY requirements.txt .
RUN pip install --requirement requirements.txt

FROM base AS dev
COPY requirements-dev.txt .
RUN pip install --requirement requirements-dev.txt
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

FROM base AS runtime
COPY --chown=app:app . .
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
