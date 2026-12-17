FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY terminal.py .
COPY test.py .

# Checkov CKV_DOCKER_3: container must run as a non-root user.
RUN groupadd -g 10014 appuser \
 && useradd -u 10014 -g appuser -m -s /bin/bash appuser \
 && chown -R 10014:10014 /app

USER 10014

EXPOSE 8080

CMD ["python", "test.py"]
CMD ["python", "terminal.py"]
