FROM python:3.12-slim

# No .pyc files, and logs are written straight away (they show up in Log Analytics)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Dependencies first: this layer stays cached as long as the lock file is unchanged.
# requirements.lock pins every package, so every build is the same.
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock

COPY . .

# Don't run as root
RUN useradd --create-home appuser
USER appuser

# The version is shown on /status. The pipeline passes these in at build time.
ARG GIT_SHA=local
ARG BUILD_TIME=
ENV GIT_SHA=$GIT_SHA \
    BUILD_TIME=$BUILD_TIME

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:3000/health', timeout=4)" || exit 1

# 1) run migrations  2) start Gunicorn. exec lets Gunicorn receive signals directly.
CMD ["sh", "-c", "python migrate.py && exec gunicorn --bind 0.0.0.0:3000 --workers 2 --access-logfile - app:app"]
