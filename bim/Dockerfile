# AURA - servizio BIM: conversione IFC, clash, confronto (/api) e visualizzatore statico (/bim3d/).
# Il contesto è la cartella bim/ (usa solo quella):
#   docker build -t aura-bim:latest bim
# Dietro un proxy che ricifra il traffico si passa il suo certificato (resta fuori dall'immagine):
#   docker build --secret id=ca,src=/percorso/ca.pem -t aura-bim:latest bim

# --- visualizzatore: costruito con vite se i sorgenti ci sono, altrimenti il servizio parte senza
FROM node:22-bookworm-slim AS web
WORKDIR /app/bim
COPY package.json package-lock.json ./
RUN --mount=type=secret,id=ca if [ -s /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    npm ci --no-audit --no-fund
COPY . ./
RUN mkdir -p dist/web \
 && if ls vite.config.* >/dev/null 2>&1; then npm run build && test -f dist/web/index.html; \
    else echo "Visualizzatore assente: immagine con le sole API"; fi

# --- dipendenze del solo servizio
FROM node:22-bookworm-slim AS dipendenze
WORKDIR /app/bim
COPY package.json package-lock.json ./
RUN --mount=type=secret,id=ca if [ -s /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    npm ci --omit=dev --no-audit --no-fund --ignore-scripts

# --- immagine finale
FROM node:22-bookworm-slim

# Licenza: AGPL-3.0-or-later (testo in LICENSE, alla radice del repository)
LABEL org.opencontainers.image.title="atti-pa-bim" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.source="https://github.com/francesco74/atti-pa"

ENV NODE_ENV=production
WORKDIR /app/bim
COPY package.json package-lock.json ./
COPY --from=dipendenze /app/bim/node_modules ./node_modules
COPY src/server ./src/server
COPY --from=web /app/bim/dist/web ./dist/web

RUN useradd --system --uid 10001 app
USER 10001
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:'+(process.env.BIM_PORTA||8080)+'/healthz',{signal:AbortSignal.timeout(4000)}).then(r=>process.exit(r.ok?0:1),()=>process.exit(1))"]
# node come processo 1 gestisce da sé SIGTERM; --init (o init: true) se si vogliono raccogliere i processi orfani
CMD ["node", "src/server/index.js"]
