FROM postgres:16-bookworm
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pip \
    && pip3 install --break-system-packages fastapi==0.115.6 uvicorn==0.34.0 "psycopg[binary]==3.2.3" \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY main.py .
EXPOSE 8001
ENTRYPOINT ["python3", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
