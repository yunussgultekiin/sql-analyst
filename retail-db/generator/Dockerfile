# syntax=docker/dockerfile:1

FROM python:3.14.10-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    XDG_CACHE_HOME=/tmp/.cache

RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl graphviz fonts-dejavu-core \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl --fail --silent --show-error --location https://www.postgresql.org/media/keys/ACCC4CF8.asc \
        --output /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt trixie-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install --yes --no-install-recommends postgresql-client-16 \
    && apt-get purge --yes --auto-remove curl \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system --gid 10001 generator \
    && useradd --system --uid 10001 --gid generator --no-create-home --shell /usr/sbin/nologin generator

WORKDIR /app

COPY requirements.txt .
RUN pip install --requirement requirements.txt

COPY src ./src
COPY sql ./sql
COPY checks ./checks

USER generator
ENTRYPOINT ["python", "-m", "src"]
