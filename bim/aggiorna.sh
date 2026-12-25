#!/usr/bin/env bash
# AURA – aggiornamento della libreria del servizio BIM (That Open, web-ifc, three). Mai automatico: si lancia a mano
# quando arriva l'e-mail del lunedì o da BIM → Configurazione → Aggiornamenti.
#
#   bim/aggiorna.sh                      confronta le versioni installate con quelle del registro npm, non cambia nulla
#   bim/aggiorna.sh --tutto              prova l'ultima versione stabile di tutti i pacchetti (three: quella che usa That Open)
#   bim/aggiorna.sh three@0.189.0 ...    prova le versioni indicate (esatte)
#   bim/aggiorna.sh --ripristina         torna alla versione di prima (pacchetti e immagine)
#   --env FILE                           .env in cui scrivere BIM_IMMAGINE (predefinito: quello nella radice di AURA;
#                                        sul server del solo servizio: deploy/docker/.env)
#
# Lavora su una copia: cambia le versioni, rifà il lock, esegue `npm test` e la build del visualizzatore, costruisce
# l'immagine con un'etichetta nuova e la accende per prova. Solo se TUTTO riesce copia package.json e package-lock.json e
# scrive BIM_IMMAGINE nel .env; altrimenti restano i file e l'immagine di prima. Il servizio in funzione non si tocca:
# alla fine il comando da eseguire è scritto a schermo.
# Serve Docker; Node 22 no (se manca, npm gira in un contenitore node:22).
set -euo pipefail

BIM="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PRIMA="$BIM/.precedente"
ENVFILE="$BIM/../.env"
PACCHETTI=(@thatopen/components @thatopen/components-front @thatopen/fragments web-ifc three)
IMMAGINE_NODE="${BIM_IMMAGINE_NODE:-node:22-bookworm-slim}"
LAVORO="" PROVA="" ETICHETTA="" RIUSCITO=no MODO=controlla
RICHIESTI=()

dice() { printf '\n== %s\n' "$*"; }
errore() { printf 'ERRORE: %s\n' "$*" >&2; exit 1; }

while [ $# -gt 0 ]; do
    case "$1" in
        --tutto) MODO=tutto ;;
        --ripristina) MODO=ripristina ;;
        --env) [ $# -ge 2 ] || errore "--env vuole il percorso di un file"; ENVFILE="$2"; shift ;;
        -h | --help) sed -n '2,19p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 0 ;;
        -*) errore "opzione sconosciuta: $1 (vedi --help)" ;;
        *) [[ "$1" =~ ^(@[a-z0-9-]+/)?[a-z0-9._-]+@[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?$ ]] \
               || errore "«$1»: serve pacchetto@versione esatta, es. three@0.189.0"
           MODO=indicati; RICHIESTI+=("$1") ;;
    esac
    shift
done

export NPM_CONFIG_UPDATE_NOTIFIER=false
AMBIENTE=(-e NPM_CONFIG_UPDATE_NOTIFIER) ARGOMENTI=()
for v in HTTP_PROXY HTTPS_PROXY NO_PROXY; do
    if [ -n "${!v:-}" ]; then AMBIENTE+=(-e "$v"); ARGOMENTI+=(--build-arg "$v"); fi
done
# npm e node: quelli del computer se bastano, altrimenti in un contenitore che vede solo la copia di lavoro
if command -v npm >/dev/null && [ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -ge 22 ]; then
    nodo() { (cd "$LAVORO" && "$@"); }
else
    nodo() {
        # le variabili del proxy si passano solo se ci sono: vuote toglierebbero quelle della configurazione di Docker
        docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp ${AMBIENTE[@]+"${AMBIENTE[@]}"} \
            -v "$LAVORO:/lavoro" -w /lavoro "$IMMAGINE_NODE" "$@"
    }
fi

installata() { nodo node -p 'const p=require("./package.json");(p.dependencies||{})[process.argv[1]]||(p.devDependencies||{})[process.argv[1]]||""' "$1"; }

# scrive BIM_IMMAGINE nel .env (valore vuoto = immagine predefinita del compose); 1 = file assente
scrivi_env() {
    [ -f "$ENVFILE" ] || return 1
    local nuovo; nuovo="$(mktemp)"
    grep -v '^BIM_IMMAGINE=' "$ENVFILE" > "$nuovo" || true
    [ -z "$1" ] || printf 'BIM_IMMAGINE=%s\n' "$1" >> "$nuovo"
    cat "$nuovo" > "$ENVFILE"  # cat e non mv: restano proprietario e permessi
    rm -f "$nuovo"
}

riavvio() {
    if [ "$(basename "$(dirname "$(realpath -m "$ENVFILE")")")" = docker ]; then
        echo "  cd $(dirname "$(realpath -m "$ENVFILE")") && docker compose -f compose.bim.yml up -d"
    else
        echo "  docker compose --profile bim up -d bim"
    fi
}

if [ "$MODO" = ripristina ]; then
    [ -f "$PRIMA/package.json" ] || errore "nessuna versione precedente salvata in $PRIMA"
    cp "$PRIMA/package.json" "$PRIMA/package-lock.json" "$BIM/"
    immagine="$(cat "$PRIMA/immagine")"
    if scrivi_env "$immagine"; then echo "Nel file $ENVFILE: BIM_IMMAGINE=${immagine:-(predefinita)}"
    else echo "File $ENVFILE assente: imposta tu BIM_IMMAGINE=$immagine"; fi
    rm -rf "$PRIMA"
    echo "Ripristinati package.json e package-lock.json di prima. Per usare l'immagine di prima:"
    riavvio
    exit 0
fi

[ -f "$BIM/package.json" ] && [ -f "$BIM/package-lock.json" ] || errore "mancano package.json o package-lock.json in $BIM"
LAVORO="$(mktemp -d)"

fine() {
    local esito=$?
    [ -z "$PROVA" ] || docker rm -f "$PROVA" >/dev/null 2>&1 || true
    if [ "$RIUSCITO" = no ] && [ "$MODO" != controlla ]; then
        [ -z "$ETICHETTA" ] || docker image rm "$ETICHETTA" >/dev/null 2>&1 || true
        printf '\nAGGIORNAMENTO NON RIUSCITO: restano le versioni di prima (package.json, lock, immagine e servizio invariati).\n' >&2
        printf 'Il motivo è nelle righe qui sopra.\n' >&2
        [ "$esito" -ne 0 ] || esito=1
    fi
    rm -rf "$LAVORO"
    exit "$esito"
}
trap fine EXIT
trap 'exit 130' INT TERM

tar -C "$BIM" --exclude=./node_modules --exclude=./dist --exclude=./.precedente -cf - . | tar -C "$LAVORO" -xf -

dice "Versioni"
printf '%-30s %-12s %s\n' pacchetto installata "da provare"
NUOVE=()
for p in "${PACCHETTI[@]}"; do
    ora="$(installata "$p")"; ultima="$(nodo npm view "$p" dist-tags.latest)"
    # three esce ogni mese e That Open la segue in ritardo: si propone quella con cui prova la libreria
    if [ "$p" = three ]; then
        provata="$(nodo npm view @thatopen/components-front@latest devDependencies.three)"
        [[ "$provata" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] && ultima="$provata"
    fi
    [ -n "$ultima" ] || errore "il registro npm non dice la versione di $p"
    printf '%-30s %-12s %s\n' "$p" "${ora:--}" "$ultima$([ "$ora" = "$ultima" ] || echo '   <- diversa')"
    if [ -n "$ora" ] && [ "$ora" != "$ultima" ] && [ "$(printf '%s\n' "$ora" "$ultima" | sort -V | tail -1)" = "$ultima" ] && [[ "$ultima" != *-* ]]; then NUOVE+=("$p@$ultima"); fi
done
if [ "$MODO" = controlla ]; then
    if [ ${#NUOVE[@]} -eq 0 ]; then echo "Tutto aggiornato."; else echo "Per provarle: bim/aggiorna.sh --tutto   oppure   bim/aggiorna.sh ${NUOVE[*]}"; fi
    exit 0
fi
[ "$MODO" = tutto ] && RICHIESTI=(${NUOVE[@]+"${NUOVE[@]}"})
if [ ${#RICHIESTI[@]} -eq 0 ]; then echo "Tutto aggiornato: niente da fare."; RIUSCITO=si; exit 0; fi

# i pacchetti legati seguono da soli: three-mesh-bvh nella versione fissata da components, i tipi di three
for r in "${RICHIESTI[@]}"; do
    versione="${r##*@}"
    case "$r" in
        @thatopen/components@*)
            bvh="$(nodo npm view "$r" dependencies.three-mesh-bvh)"
            if [[ "$bvh" =~ ^[0-9.]+$ ]] && [ -n "$(installata three-mesh-bvh)" ]; then RICHIESTI+=("three-mesh-bvh@$bvh"); fi ;;
        three@*)
            tipi="$(nodo npm view "@types/three@~${versione%.*}.0" version --json 2>/dev/null | grep -oE '[0-9]+\.[0-9]+\.[0-9]+' | tail -1 || true)"
            if [ -n "$tipi" ] && [ -n "$(installata @types/three)" ]; then RICHIESTI+=("@types/three@$tipi"); fi ;;
    esac
done

dice "Versioni nuove e lock: ${RICHIESTI[*]}"
nodo npm install --package-lock-only --save-exact --no-audit --no-fund "${RICHIESTI[@]}" \
    || errore "npm non prepara il lock con queste versioni"
dice "Installazione dal lock"
nodo npm ci --no-audit --no-fund \
    || errore "installazione non riuscita. Con ERESOLVE qui sopra le versioni non vanno d'accordo: aggiorna insieme i pacchetti che npm nomina, o aspetta che escano"
dice "Prove (npm test)"
nodo npm test
dice "Visualizzatore (npm run build)"
nodo npm run build
rm -rf "$LAVORO/node_modules" "$LAVORO/dist"

ETICHETTA="aura-bim:$(date +%Y%m%d-%H%M%S)"
dice "Immagine $ETICHETTA"
docker build ${ARGOMENTI[@]+"${ARGOMENTI[@]}"} -t "$ETICHETTA" "$LAVORO"

dice "Accensione di prova"
PROVA="$(docker run -d --read-only --tmpfs /tmp --cap-drop ALL -e BIM_API_KEY=solo-per-la-prova "$ETICHETTA")"
risposta=""
for _ in $(seq 20); do
    sleep 1
    risposta="$(docker exec "$PROVA" node -e "fetch('http://127.0.0.1:8080/versione').then(r=>r.text()).then(t=>console.log(t))" 2>/dev/null || true)"
    [ -z "$risposta" ] || break
done
[ -n "$risposta" ] || { docker logs --tail 40 "$PROVA" >&2; errore "l'immagine nuova non risponde"; }
echo "$risposta"
docker rm -f "$PROVA" >/dev/null; PROVA=""

# da qui in poi si cambia l'installazione
mkdir -p "$PRIMA"
cp "$BIM/package.json" "$BIM/package-lock.json" "$PRIMA/"
{ grep '^BIM_IMMAGINE=' "$ENVFILE" 2>/dev/null || true; } | tail -1 | cut -d= -f2- > "$PRIMA/immagine"
cp "$LAVORO/package.json" "$LAVORO/package-lock.json" "$BIM/"
RIUSCITO=si
dice "Riuscito: immagine $ETICHETTA"
if scrivi_env "$ETICHETTA"; then echo "Scritto BIM_IMMAGINE=$ETICHETTA in $ENVFILE"
else echo "File $ENVFILE assente: scrivi BIM_IMMAGINE=$ETICHETTA nel .env del server del servizio"; fi
echo "Per usarla:"
riavvio
echo "Per tornare indietro:  bim/aggiorna.sh --ripristina$([ "$ENVFILE" = "$BIM/../.env" ] || echo " --env $ENVFILE")"
echo "Se questa cartella è un clone di git: salva package.json e package-lock.json con un commit, oppure prima del"
echo "prossimo git pull esegui  git checkout bim/package.json bim/package-lock.json"
