FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
# /app is root-owned, so the nexora user cannot create pip's cache in its home dir.
ENV PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --gid 1000 nexora \
    && useradd --uid 1000 --gid nexora --home-dir /app --shell /usr/sbin/nologin nexora

COPY requirements.txt .
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY --chown=nexora:nexora . .

RUN sed -i 's/\r$//' /app/docker-entrypoint.sh \
    && chmod +x /app/docker-entrypoint.sh \
    && mkdir -p /app/.gunicorn /app/data /app/staticfiles \
    && chown -R nexora:nexora /app/.gunicorn /app/data /app/staticfiles

USER nexora

EXPOSE 8000

ENTRYPOINT ["/app/docker-entrypoint.sh"]

# One process, because the rate limit counters live in its memory (app/rate_limit.py).
CMD ["gunicorn", "nexora.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "8", "--timeout", "120", "--access-logfile", "-", "--error-logfile", "-"]
