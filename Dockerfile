FROM node:22-alpine AS frontend
WORKDIR /build
COPY package.json vite.config.js index.html ./
COPY src ./src
RUN npm install --no-audit --no-fund && npm run build
FROM python:3.13-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ca-certificates && rm -rf /var/lib/apt/lists/* && useradd -r -u 10001 axis && mkdir /data && chown axis:axis /data
COPY server.py google_integration.py /app/
COPY web /app/web
COPY --from=frontend /build/web/dist /app/web/dist
USER axis
ENV AXIS_HOST=0.0.0.0 PORT=8080 AXIS_DB=/data/axis.sqlite3 AXIS_SEED=/data/starter-backup.json PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
#VOLUME ["/data"] commented for deployment on 5 dec 2026 by Richa
CMD ["python", "server.py"]
