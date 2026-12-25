#!/usr/bin/env bash
# Costruisce le immagini di AURA e le pubblica in un registry.
#
#   deploy/immagini.sh 0.1.0              # costruisce e pubblica la versione 0.1.0
#   deploy/immagini.sh 0.1.0 --solo-build # costruisce soltanto
#   REGISTRY=altro.registry/progetto deploy/immagini.sh 0.1.0
#   REGISTRY=ghcr.io/statocritico PREFISSO=aura- deploy/immagini.sh 0.1.0   # GitHub Container
#       Registry: ghcr.io/statocritico/aura-api, aura-worker... (installazione deploy/docker,
#       AURA_REGISTRY e AURA_VERSIONE nel .env). Di norma le pubblica il workflow
#       .github/workflows/immagini.yml ai tag v*; questo script serve per un registry interno.
#   COMPONENTI="api worker" deploy/immagini.sh 0.1.0   # solo alcuni componenti
#
# Da eseguire su una macchina della rete interna, dopo `docker login` sul registry; la
# macchina deve poter scaricare le immagini di base (Python, Flutter, nginx). Dopo la
# pubblicazione aggiornare newTag in deploy/k8s/kustomization.yaml e applicare i manifest.
set -euo pipefail

REGISTRY="${REGISTRY:-registry.intranet.provincia.lucca/atti.pa}"
PREFISSO="${PREFISSO:-}"  # davanti al nome del componente, es. aura-
# componente -> contesto di build (i facoltativi, profili visure, bim e mcp, hanno un contesto proprio)
declare -A CONTESTO=(
    [api]=. [converter]=. [worker]=. [normattiva-sync]=. [frontend]=. [mcp-specialistica]=. [mcp-siseps]=. [mcp-anac]=. [mcp-energia]=. [mcp-contabilita]=. [mcp-rag]=. [mcp-bim]=. [mcp-acdat]=.
    [bim]=bim
    [portali-energia]=portali-energia
    [visure-sister]=visure-sister [mcp-normattiva-adellorto]=deploy/mcp/normattiva-mcp [mcp-istat]=deploy/mcp/istat-mcp
)
# predefiniti: i 5 componenti del cluster (deploy/k8s) e i servizi facoltativi del compose
read -r -a COMPONENTI <<< "${COMPONENTI:-api converter worker normattiva-sync frontend mcp-specialistica mcp-siseps mcp-anac mcp-energia mcp-contabilita mcp-rag mcp-bim mcp-acdat bim visure-sister portali-energia mcp-normattiva-adellorto mcp-istat}"

versione="${1:-}"
if [[ -z "$versione" || "$versione" == -* ]]; then
    echo "Uso: $0 VERSIONE [--solo-build]" >&2
    exit 2
fi
pubblica=true
[[ "${2:-}" == "--solo-build" ]] && pubblica=false

# le immagini si costruiscono dalla radice del repository
cd "$(dirname "$0")/.."

for c in "${COMPONENTI[@]}"; do
    immagine="$REGISTRY/$PREFISSO$c:$versione"
    contesto="${CONTESTO[$c]:-}"
    if [[ -z "$contesto" ]]; then
        echo "Componente sconosciuto: $c" >&2
        exit 2
    fi
    echo "==> $immagine"
    if [[ "$contesto" == "." ]]; then
        docker build -f "$c/Dockerfile" -t "$immagine" .
    else
        docker build -f "$contesto/Dockerfile" -t "$immagine" "$contesto"
    fi
done

if $pubblica; then
    for c in "${COMPONENTI[@]}"; do
        docker push "$REGISTRY/$PREFISSO$c:$versione"
    done
    echo "Pubblicate in $REGISTRY con la versione $versione."
    echo "Kubernetes: aggiorna newTag in deploy/k8s/kustomization.yaml, poi: kubectl apply -k deploy/k8s"
    echo "Docker: AURA_VERSIONE=$versione (e AURA_REGISTRY=$REGISTRY se diverso da ghcr.io/statocritico,"
    echo "        con PREFISSO=aura-) nel .env del server, poi: docker compose pull && docker compose up -d"
fi
