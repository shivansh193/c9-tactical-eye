# The public demo: the full app running on invented matches. No licensed data
# goes in; see .dockerignore, which only lets source code through.
FROM node:24-slim AS site
WORKDIR /app
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci
COPY dashboard/ ./
ENV STATIC_EXPORT=1 NEXT_PUBLIC_API_URL="" NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml ./
COPY pipeline/ pipeline/
COPY api/ api/
RUN pip install --no-cache-dir .
RUN python -m tacticaleye_pipeline.sample --out /app/data
COPY --from=site /app/out site/
ENV TACTICALEYE_DB=/app/data/sample.duckdb \
    TACTICALEYE_UPLOADS=sandbox \
    TACTICALEYE_SANDBOXES=/tmp/sandboxes \
    TACTICALEYE_SITE=/app/site
USER nobody
EXPOSE 8000
CMD ["sh", "-c", "uvicorn tacticaleye_api.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
