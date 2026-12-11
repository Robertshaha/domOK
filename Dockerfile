FROM python:3.12-slim
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc https://www.postgresql.org/media/keys/ACCC4CF8.asc \
    && . /etc/os-release \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt ${VERSION_CODENAME}-pgdg main" > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client-18 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY services/core/requirements.txt /tmp/core.txt
COPY services/stats/requirements.txt /tmp/stats.txt
RUN pip install --no-cache-dir -r /tmp/core.txt -r /tmp/stats.txt
COPY db ./db
COPY web ./web
COPY services ./services
COPY start_render.py .
ENV PYTHONUNBUFFERED=1 WEB_ROOT=/app/web BACKUP_DIR=/tmp/domok-backups
EXPOSE 8080
CMD ["python", "start_render.py"]
