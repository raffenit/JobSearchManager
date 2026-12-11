# syntax=docker/dockerfile:1

# ── Stage 1: build the React SPA ─────────────────────────────────────────────
FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── Stage 2: Python API + built SPA ──────────────────────────────────────────
FROM python:3.12-slim
WORKDIR /srv

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY prompts ./prompts
COPY --from=frontend /build/dist ./web

ENV DATABASE_URL=sqlite:////data/jobsearch.db \
    WEB_DIR=/srv/web

EXPOSE 3020
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "3020", "--proxy-headers", "--forwarded-allow-ips", "*"]
