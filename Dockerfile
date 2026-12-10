# SmartWing Tests: one image with the web UI and the app.
#   docker compose up -d --build     then open http://<this computer>:5000

# 1. Build the React UI (web/) into dist/.
FROM node:22-slim AS web
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY tsconfig.json vite.config.js astryx-themes.js ./
COPY web ./web
COPY src ./src
RUN npm run build

# 2. The Python app, serving the API and the built UI.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SMARTWING_CONFIG=/data/config.json \
    SMARTWING_HOST=0.0.0.0 \
    SMARTWING_PORT=5000
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py config.example.json docker-entrypoint.sh ./
COPY --from=web /src/dist ./dist
# config.json, smartwing.db and smartwing.log live in /data (a volume), so they survive updates.
# The entrypoint makes /data writable, then runs the app as the smartwing user.
RUN useradd --system --user-group --uid 1000 --home /app smartwing \
    && mkdir /data && chown smartwing /data
VOLUME /data
EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/api/health', timeout=4)"
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["python", "app.py"]
