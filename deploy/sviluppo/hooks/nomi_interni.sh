#!/usr/bin/env bash
# Genera la configurazione di gitleaks per i NOMI INTERNI (proposta S5, progettazione/mikeoss_segreti.md).
#
#   bash deploy/sviluppo/hooks/nomi_interni.sh <lista> <configurazione da scrivere>
#
# <lista>: file privato, FUORI dal repository, con una espressione regolare per riga (sintassi
# RE2 di Go, confronto senza distinzione tra maiuscole e minuscole); righe vuote e righe che
# cominciano con # ignorate. Sul PC: .git/aura_nomi_interni.txt o il file indicato da
# AURA_NOMI_INTERNI_FILE; in GitHub Actions: il segreto AURA_NOMI_INTERNI.
#
# La configurazione generata contiene SOLO queste regole (nessuna estensione di .gitleaks.toml):
# si usa in una seconda passata di gitleaks, separata da quella dei segreti. Gli identificativi
# delle regole sono numerati (nome-interno-1, -2…) e la descrizione è generica, così i rapporti e
# i log non ripetono la lista. Lo script non stampa mai le righe della lista.
# Esce con 0 e scrive il numero di regole su stdout; con 2 se la lista non esiste o non ha righe.
set -u
lista=${1:?manca il file della lista}
uscita=${2:?manca il file di configurazione da scrivere}
[ -r "$lista" ] || { echo "nomi_interni.sh: lista non leggibile" >&2; exit 2; }

n=0
{
  echo '# Generato da deploy/sviluppo/hooks/nomi_interni.sh: NON versionare (contiene la lista privata).'
  echo 'title = "AURA – nomi interni"'
  while IFS= read -r riga || [ -n "$riga" ]; do
    riga=${riga%$'\r'}                       # file scritti su Windows (CRLF)
    riga=$(printf '%s' "$riga" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')
    case "$riga" in ''|'#'*) continue ;; esac
    case "$riga" in *"'''"*) echo "nomi_interni.sh: riga $((n + 1)) scartata (contiene tre apici)" >&2; continue ;; esac
    n=$((n + 1))
    echo
    echo '[[rules]]'
    echo "id = \"nome-interno-$n\""
    echo 'description = "Nome interno dell azienda (lista privata AURA_NOMI_INTERNI): non va pubblicato"'
    echo "regex = '''(?i)$riga'''"
  done < "$lista"
} > "$uscita"

if [ "$n" -eq 0 ]; then
  rm -f "$uscita"
  echo "nomi_interni.sh: la lista non contiene espressioni" >&2
  exit 2
fi
echo "$n"
