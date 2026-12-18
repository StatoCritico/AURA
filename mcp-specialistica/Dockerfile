# AURA - server MCP dell'assistente specialistico (Streamable HTTP su http://<contenitore>:8000/mcp).
# Build dalla radice del repository:
#   docker build -f mcp-specialistica/Dockerfile -t atti-pa/mcp-specialistica:0.1.0 .
# oppure: docker compose --profile mcp build mcp-specialistica
FROM python:3.12-slim

# Licenza (AGPL-3.0-or-later): etichette OCI e testo nell'immagine
LABEL org.opencontainers.image.title="atti-pa-mcp-specialistica" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.source="https://github.com/francesco74/atti-pa"
COPY LICENSE NOTICE /usr/share/licenses/atti-pa/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    LOG_LEVEL=INFO

# Dipendenze dal requirements.txt del componente (include quelle di common)
WORKDIR /deps
COPY common/requirements.txt common/requirements.txt
COPY mcp-specialistica/requirements.txt mcp-specialistica/requirements.txt
RUN pip install -r mcp-specialistica/requirements.txt && rm -rf /deps

# Codice: la libreria comune come pacchetto "common", il servizio direttamente in /app
WORKDIR /app
COPY common/ /app/common/
COPY mcp-specialistica/src/ /app/
ENV PYTHONPATH=/app

RUN useradd --system --uid 10001 app
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --retries=3 \
  CMD python -c "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "--factory", "servizio:crea_app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", \
     "--log-level", "warning"]
