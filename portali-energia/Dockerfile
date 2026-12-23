# Servizio portali-energia di AURA (accesso assistito ai portali dell'energia: e-distribuzione, Portale Consumi).
# Derivato da visura-api di zornade (https://github.com/zornade/visura-api), AGPL-3.0-only.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright \
    DATI_DIR=/dati

WORKDIR /app
COPY requirements.txt .
# Chromium di Playwright con le librerie di sistema (come root), poi utente non root
RUN pip install -r requirements.txt \
 && playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/* \
 && useradd -m -u 1000 -s /usr/sbin/nologin portali \
 && mkdir -p /dati \
 && chown -R portali:portali /dati /ms-playwright

COPY src ./src
COPY README.md ./

USER 1000
VOLUME ["/dati"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"

# UN SOLO processo: lo stato delle sessioni è in memoria. Niente log di accesso (le schermate
# si chiedono più volte al secondo); i corpi delle richieste non sono mai registrati.
CMD ["uvicorn", "src.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
