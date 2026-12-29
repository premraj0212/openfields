FROM node:22-slim AS web
WORKDIR /app/web
COPY web/package*.json ./
RUN npm ci
COPY web ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE NOTICE ./
COPY src ./src
COPY --from=web /app/src/openfields/static ./src/openfields/static
RUN uv sync --frozen --no-dev && useradd --create-home openfields && mkdir /data && chown openfields /data
USER openfields
VOLUME /data
EXPOSE 8000
CMD ["/app/.venv/bin/openfields", "start", "--host", "0.0.0.0", "--data", "/data", "--no-open"]
