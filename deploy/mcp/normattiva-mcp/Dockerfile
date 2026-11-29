# AURA - server MCP normattiva-mcp (adellorto/normattiva-mcp, MIT) in Streamable HTTP.
# Il pacchetto npm è un server stdio: supergateway (MIT) lo espone su http://<contenitore>:8000/mcp.
# Versioni fissate: normattiva-mcp 0.1.4 (quella supportata dall'autore; la 0.2.x è ritirata) e
# supergateway 4.3.1. Nessun codice dell'autore nel repository di AURA: si scarica da npm alla costruzione.
FROM node:22-slim
RUN npm install -g --no-fund --no-audit normattiva-mcp@0.1.4 supergateway@4.3.1 && npm cache clean --force
USER node
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=5s --retries=3 \
  CMD node -e "fetch('http://127.0.0.1:8000/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["supergateway", "--stdio", "normattiva-mcp", "--outputTransport", "streamableHttp", "--stateful", \
     "--sessionTimeout", "600000", "--port", "8000", "--healthEndpoint", "/healthz"]
