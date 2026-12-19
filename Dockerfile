# Two stages. The first installs the locked packages into a virtual environment; the second copies
# only that environment, so pip and the build tools never ship. The base image is pinned by digest
# (Dependabot moves the pin), and every package is checked against its hash in requirements.txt (made from requirements.in by pip-compile).
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt /tmp/requirements.txt
RUN python -m venv /venv \
 && /venv/bin/pip install --no-compile --require-hashes -r /tmp/requirements.txt \
 && /venv/bin/pip uninstall -y pip

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS runtime
LABEL org.opencontainers.image.source="https://github.com/the-best-Knight/budget"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/venv/bin:$PATH" \
    BUDGET_DB=/data/budget.db \
    BACKUP_DIR=/data/backups \
    BUDGET_KEY_FILE=/secrets/budget.key

# Security fixes for the base system, so known holes don't wait for the next base image.
# CI builds this stage without cache (no-cache-filters in image.yml), so this upgrade runs
# every time and a stale cached layer can't hide a fix that's already in trixie-security.
# pip comes out too: nothing installs packages at run time.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/* \
 && python -m pip uninstall -y pip \
 && useradd --uid 1000 --gid 10 --no-create-home --shell /usr/sbin/nologin budget \
 && mkdir /data /secrets /backups && chown 1000:10 /data /secrets /backups && chmod 770 /data /backups && chmod 700 /secrets

COPY --from=build /venv /venv
WORKDIR /srv
COPY app ./app
# User 1000, group 10: the usual owner of a NAS share, so folders mounted from one need no chown.
# Another owner: set PUID and PGID in .env (compose.yaml passes them as the user). The app never
# changes owners when it starts; it says which folder it can't write instead.
USER 1000:10
VOLUME /data /secrets
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/')"]
# One worker on purpose: two-step tickets are kept in memory and the daily backup thread must run
# once. More workers would split those between processes.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--no-proxy-headers", "--workers", "1"]
