#!/bin/bash
# AURA intera sul proprio computer, con dati inventati. Vedi README.md.
#   avvia.sh        avvia (o riavvia) tutto; il database e l'archivio restano
#   avvia.sh nuovo  ricomincia da un database e un archivio vuoti
#   avvia.sh ferma  ferma i processi
set -e
QUI=$(cd "$(dirname "$0")" && pwd); W=$(cd "$QUI/../../../.." && pwd)
D=${PROVA_CARTELLA:-/tmp/aura_insieme}; P=${PROVA_PORTA:-8500}
DB=${PROVA_DB:-aura_insieme}; UTENTE_DB=${PROVA_DB_UTENTE:-root}; HOST_DB=${PROVA_DB_HOST:-127.0.0.1}; PORTA_DB=${PROVA_DB_PORTA:-33306}
MY="mysql -u$UTENTE_DB -h$HOST_DB -P$PORTA_DB --default-character-set=utf8mb4"
PY=${PYTHON:-python}
mkdir -p "$D"
if [ -f "$D/processi" ]; then while read -r p; do kill "$p" 2>/dev/null || true; done < "$D/processi"; rm "$D/processi"; sleep 2; fi
[ "$1" = ferma ] && exit 0

if [ "$1" = nuovo ] || ! $MY -e "USE $DB" 2>/dev/null; then
  rm -rf "$D/archivio" "$D/interno"
  $MY -e "DROP DATABASE IF EXISTS $DB; CREATE DATABASE $DB CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
  for f in "$W"/deploy/k8s/sql/*.sql; do $MY "$DB" < "$f" > "$D/sql.log" 2>&1 || { echo "Migrazione non riuscita: $f"; cat "$D/sql.log"; exit 1; }; done
fi
mkdir -p "$D/archivio" "$D/interno" "$D/tmp"

export DATABASE_URL="mysql+aiomysql://$UTENTE_DB@$HOST_DB:$PORTA_DB/$DB" AURA_ARCHIVIO_CONTRATTI="$D/archivio" ARCHIVIO_DIR="$D/interno" ARCHIVI_TMP="$D/tmp"
export JWT_SECRET=solo-per-la-prova-in-locale-0123456789abcdef CHIAVE_CIFRATURA=solo-per-la-prova-in-locale-0123456789abcdef COOKIE_SECURE=false
export SECONDO_FATTORE_AMMINISTRATORI=false BIM_URL="http://127.0.0.1:$((P + 2))" BIM_API_KEY=chiave-di-prova ENV_FILE=/dev/null LOG_LEVEL=${LOG_LEVEL:-INFO}
export LLM_PROVIDER=openai_compatibile LLM_MODEL=simulato LLM_BASE_URL="http://127.0.0.1:$((P + 3))/v1" NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
"$PY" "$QUI/dati.py"

parti() { local nome=$1; shift; nohup setsid "$@" > "$D/$nome.log" 2>&1 < /dev/null & echo $! >> "$D/processi"; }
cd "$D"
BIM_PORTA=$((P + 2)) parti bim node "$W/bim/src/server/index.js"
PORTA=$((P + 3)) parti modello node "$QUI/modello_finto.mjs"
WEB_HOST=127.0.0.1 WEB_PORT=$((P + 1)) PYTHONPATH="$W/api/src:$W${PYTHONPATH:+:$PYTHONPATH}" parti api "$PY" -m gunicorn -c python:gunicorn_conf 'main:create_app()'
parti worker "$PY" "$QUI/worker_bim.py"
PORTA=$P API="http://127.0.0.1:$((P + 1))" BIM="http://127.0.0.1:$((P + 2))" WEB="$W/frontend/src/build/web" parti proxy node "$QUI/proxy.mjs"
for i in $(seq 60); do curl -sf --noproxy '*' "http://localhost:$P/api/v1/ready" > /dev/null && break; sleep 1; done
curl -sf --noproxy '*' "http://localhost:$P/api/v1/ready" > /dev/null || { echo "L'API non risponde: $D/api.log"; exit 1; }
echo "http://localhost:$P/   registri in $D/*.log"
