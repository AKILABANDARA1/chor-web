# Python 3.9 reached end of security support in Oct 2025; this app has no
# 3.9-specific requirements, so it is pinned to a current release. Change the
# tag back to python:3.9-slim if your pipeline requires it.
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    WEB_TERMINAL_CWD=/app \
    WEB_TERMINAL_TIMEOUT=30

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# python:*-slim ships sh, bash and coreutils but NOT curl, dig, ps, ss, etc.
# Uncomment if you need them available in the shell.
# RUN apt-get update && apt-get install -y --no-install-recommends \
#         curl ca-certificates dnsutils iproute2 procps net-tools \
#     && rm -rf /var/lib/apt/lists/*

COPY web_terminal.py .

RUN groupadd -g 10001 appuser \
 && useradd -u 10001 -g appuser -s /bin/bash -m -d /home/appuser appuser \
 && chown -R 10001:10001 /app

USER 10001

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2).status==200 else 1)"

# --workers 1 keeps a single in-process token when WEB_TERMINAL_TOKEN is unset.
# --timeout must exceed WEB_TERMINAL_TIMEOUT or gunicorn kills the worker
# mid-command.
CMD ["gunicorn", \
     "--bind", "0.0.0.0:8080", \
     "--workers", "1", \
     "--threads", "4", \
     "--timeout", "60", \
     "--access-logfile", "-", \
     "--error-logfile", "-", \
     "web_terminal:app"]
