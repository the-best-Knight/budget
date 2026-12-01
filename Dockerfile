FROM python:3.12-slim
LABEL org.opencontainers.image.source="https://github.com/the-best-Knight/budget"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    BUDGET_DB=/data/budget.db \
    BACKUP_DIR=/data/backups

WORKDIR /srv
# Security fixes for the base system, so known holes don't wait for the next base image
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-compile -r requirements.txt \
 && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin budget \
 && mkdir /data /secrets && chown budget:budget /data /secrets && chmod 700 /secrets

COPY app ./app
USER budget
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/')"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
