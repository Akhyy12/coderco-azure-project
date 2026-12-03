FROM python:3.12-slim

# Python skriver inga .pyc-filer och loggar direkt (syns i Log Analytics)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Beroenden först – det lagret cachas så länge requirements.txt inte ändras
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Kör inte som root. /data/uploads används för filer när appen körs lokalt.
RUN useradd --create-home appuser && mkdir -p /data/uploads && chown appuser /data/uploads
USER appuser

# Versionen syns på /status. Pipelinen skickar in dem vid bygget.
ARG GIT_SHA=lokal
ARG BUILD_TIME=
ENV GIT_SHA=$GIT_SHA \
    BUILD_TIME=$BUILD_TIME

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:3000/health', timeout=4)" || exit 1

# 1) skapa tabellerna  2) starta Gunicorn. exec gör att Gunicorn får signaler direkt.
CMD ["sh", "-c", "python migrate.py && exec gunicorn --bind 0.0.0.0:3000 --workers 2 --access-logfile - app:app"]
