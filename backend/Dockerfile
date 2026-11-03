# syntax=docker/dockerfile:1
ARG PYTHON_VERSION=3.14

# uv binary only; the course repo pins this tag
FROM ghcr.io/astral-sh/uv:0.12.17 AS uv

# ---- build stage: install locked dependencies, then the project ----
FROM python:${PYTHON_VERSION}-slim AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project
COPY backend/ ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# ---- runtime stage: no uv, no cache, non-root ----
FROM python:${PYTHON_VERSION}-slim AS runtime
RUN useradd --create-home --uid 10001 app \
 && mkdir -p /app/uploads \
 && chown app:app /app/uploads
WORKDIR /app
COPY --from=build --chown=app:app /app /app
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
