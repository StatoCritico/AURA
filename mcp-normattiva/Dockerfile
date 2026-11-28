# Server MCP Normattiva di AURA (facoltativo). Build dalla radice del repository:
#   docker build -f mcp-normattiva/Dockerfile -t aura/mcp-normattiva:0.1.0 .
FROM python:3.12-slim

LABEL org.opencontainers.image.title="aura-mcp-normattiva" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later"
COPY LICENSE NOTICE /usr/share/licenses/aura/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MCP_HOST=0.0.0.0 \
    MCP_PORT=8010

WORKDIR /deps
COPY mcp-normattiva/requirements.txt requirements.txt
RUN pip install -r requirements.txt && rm -rf /deps

# solo il client Normattiva e la configurazione di common, non tutta la libreria
WORKDIR /app
COPY common/config.py /app/common/config.py
COPY common/normattiva/ /app/common/normattiva/
COPY mcp-normattiva/src/ /app/
ENV PYTHONPATH=/app

RUN useradd --system --uid 10001 app
USER 10001
EXPOSE 8010

CMD ["python", "/app/server.py", "--http"]
