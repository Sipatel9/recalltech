# RecallTech cloud image: builds the React app, then runs FastAPI serving
# both the app and the API from one address.

# ---- 1. Build the React app ----
FROM node:22-slim AS frontend
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. Python backend ----
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    RECALLTECH_FRONTEND_DIST=/app/frontend_dist \
    TZ=Europe/London
WORKDIR /app/backend
COPY backend/requirements-cloud.txt ./
RUN pip install -r requirements-cloud.txt
COPY backend/ ./
COPY --from=frontend /web/dist /app/frontend_dist
COPY deploy/start.sh /app/start.sh
RUN sed -i "s/\r$//" /app/start.sh && chmod +x /app/start.sh && rm -f .env
EXPOSE 10000
CMD ["/app/start.sh"]
