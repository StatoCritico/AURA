# Build dalla radice del repository:
#   docker build -f frontend/Dockerfile -t atti-pa/frontend:0.1.0 .

# --- Compilazione Flutter Web --------------------------------------------------------
FROM ghcr.io/cirruslabs/flutter:stable AS build

WORKDIR /app
COPY frontend/src/pubspec.yaml ./
RUN flutter pub get

COPY frontend/src/ ./
# --no-wasm-dry-run: senza, Flutter fa in parallelo anche una compilazione di prova per WebAssembly (che
# AURA non usa) e il picco di memoria passa da circa 1,5 a quasi 5 GB: il 25/12/2026 ha bloccato datitec
RUN flutter analyze --no-fatal-infos --no-fatal-warnings \
    && flutter test \
    && flutter build web --release --no-web-resources-cdn --no-wasm-dry-run

# --- Server statico ------------------------------------------------------------------
FROM nginxinc/nginx-unprivileged:1.27-alpine

# Licenza (AGPL-3.0-or-later): etichette OCI e testo nell'immagine
LABEL org.opencontainers.image.title="aura-frontend" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.source="https://github.com/StatoCritico/AURA"
COPY LICENSE NOTICE /usr/share/licenses/atti-pa/

# ImageMagick: icone generate all'avvio dal logo dell'installazione (config-app.sh)
USER root
RUN apk add --no-cache imagemagick
USER 101

COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/build/web /usr/share/nginx/html
# Genera config.json (e le icone del logo, se montato) all'avvio
COPY --chmod=755 frontend/config-app.sh /docker-entrypoint.d/40-config-app.sh
ENV API_URL="" \
    LOG_LEVEL=INFO

EXPOSE 8080
