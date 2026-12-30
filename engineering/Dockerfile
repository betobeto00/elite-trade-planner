FROM node:24-alpine AS frontend

WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ETP_ENGINEERING_HOME=/tmp/etp-engineering

WORKDIR /app
COPY pyproject.toml ./
COPY app ./app
COPY migrations ./migrations
COPY migrations_postgres ./migrations_postgres
COPY data ./data
COPY --from=frontend /build/frontend/dist ./frontend/dist

RUN pip install --no-cache-dir .

EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
