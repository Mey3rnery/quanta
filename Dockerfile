# --- build the React UI ------------------------------------------------------
FROM node:22-slim AS ui
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build   # writes to /build/src/quanta/static/dist

# --- Python app ----------------------------------------------------------------
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 \
    QUANTA_DATA_DIR=/data
WORKDIR /app
# RASPA3 (Monte Carlo) does not load without the OpenCL loader, even to run on the processor
RUN apt-get update && apt-get install -y --no-install-recommends ocl-icd-libopencl1 && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --extra postgres --no-install-project
COPY src/ src/
COPY --from=ui /build/src/quanta/static/dist src/quanta/static/dist
RUN uv sync --frozen --no-dev --extra postgres

RUN useradd --system --uid 1000 quanta && mkdir -p /data && chown quanta /data
USER quanta
VOLUME /data
EXPOSE 8642
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8642/api/health')"
CMD ["/app/.venv/bin/quanta", "serve", "--host", "0.0.0.0", "--port", "8642"]
