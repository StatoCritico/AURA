# AURA - server MCP dell'ISTAT: ondata/istat_mcp_server (Vincenzo Patruno e Andrea Borruso, MIT) in Streamable HTTP su
# http://<contenitore>:8000/mcp/ (con la barra finale), controllo su /health.
# Versione fissata (v0.2.2, per impronta del commit) e dipendenze dal suo uv.lock. Nessun codice degli autori nel repository di
# AURA: si scarica da GitHub alla costruzione; la licenza resta nell'immagine in /app/LICENSE.txt.
# Per aggiornare: cambiare ISTAT_MCP_COMMIT, ricostruire, provare in Archivi -> Server MCP -> ISTAT.
FROM python:3.12-slim
ARG ISTAT_MCP_COMMIT=5c8aa79189723196571bc87efa05ee6b258468f6
ENV PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH \
    PORT=8000 LOG_DIR=/tmp/istat-log PERSISTENT_CACHE_DIR=/tmp/istat-cache
WORKDIR /app
RUN pip install --no-cache-dir uv==0.9.30 \
 && python -c "import io,sys,tarfile,urllib.request as u; tarfile.open(fileobj=io.BytesIO(u.urlopen('https://codeload.github.com/ondata/istat_mcp_server/tar.gz/'+sys.argv[1]).read())).extractall('/tmp/s', filter='data')" "$ISTAT_MCP_COMMIT" \
 && mv /tmp/s/*/* /app/ && rm -rf /tmp/s \
 && uv sync --frozen --no-dev --extra http \
 && useradd --uid 1000 --create-home appuser
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
CMD ["istat-mcp-http"]
