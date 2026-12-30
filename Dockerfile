FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HUB_ETAG_TIMEOUT=15 \
    HF_HUB_DOWNLOAD_TIMEOUT=60

WORKDIR /app

COPY requirements.txt .
RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY . .

RUN DJANGO_DEBUG=false \
    DJANGO_SECRET_KEY=campusfind-container-build-only-secret-key-42 \
    python manage.py collectstatic --noinput
RUN mkdir -p /data && chown 10001:10001 /data
USER 10001:10001

EXPOSE 10000

CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn config.wsgi:application --bind 0.0.0.0:${PORT:-10000} --workers 1 --threads 2 --timeout 600 --access-logfile - --error-logfile -"]
