#!/usr/bin/env bash
# AURA - fusione dei database su datitec (29/11/2026): le tabelle dei dati dell'ufficio tecnico
# (patrimonio, contratti, RUP, operatori, servizio documenti...) passano dal database `nocobase`
# al database `aura`, con dati, chiavi e trigger. Il database `nocobase` NON si tocca: resta come
# archivio fino allo spegnimento di NocoBase.
#
# Si salta tutto ciò che è di NocoBase stesso (utenti, interfaccia, collezioni, flussi, registri):
# stesso elenco di inventario_nocobase.sh. Le tabelle copiate sono scritte in elenco_tabelle.txt.
#
# Uso (su datitec, dalla cartella del repository):
#   bash deploy/datitec/fusione/fondi_database.sh            # prova: elenco, conflitti, conteggi; non scrive
#   CONFERMA=1 bash deploy/datitec/fusione/fondi_database.sh # copia davvero (prima fa le copie di sicurezza)
# Poi: NOCOBASE_DATABASE_URL vuoto nell'.env di AURA e riavvio (LEGGIMI_fusione.md).
#
# Le password non passano mai da qui: si usa la variabile del contenitore MySQL.
set -euo pipefail

CONT=${CONT:-nocobase-mysql-1}
ORIG=${ORIG:-nocobase}
DEST=${DEST:-aura}
DATA=$(date +%Y-%m-%d_%H%M)
CARTELLA=${CARTELLA:-$HOME/fusione_aura_$DATA}
# elenco esplicito delle tabelle dei dati (le altre sono di NocoBase e restano nell'archivio)
ELENCO=${ELENCO:-$(dirname "$(readlink -f "$0")")/tabelle_dati.txt}
mkdir -p "$CARTELLA"
cd "$CARTELLA"

q() {  # q <database> : SQL da stdin, uscita tabellare senza intestazioni
  sudo docker exec -i "$CONT" sh -c "exec mysql -uroot -p\"\$MYSQL_ROOT_PASSWORD\" --default-character-set=utf8mb4 -N -B $1" 2>/dev/null
}
dump() {  # dump <argomenti di mysqldump>
  sudo docker exec -i "$CONT" sh -c "exec mysqldump -uroot -p\"\$MYSQL_ROOT_PASSWORD\" --default-character-set=utf8mb4 $*" 2>/dev/null
}


echo "== 1. Tabelle dei dati in $ORIG (elenco: $ELENCO)"
echo "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA='$ORIG' AND TABLE_TYPE='BASE TABLE';" \
  | q "" | sort > tabelle_orig_tutte.txt
grep -v '^#' "$ELENCO" | sed '/^$/d' | sort > elenco_atteso.txt
comm -12 elenco_atteso.txt tabelle_orig_tutte.txt > elenco_tabelle.txt
comm -23 elenco_atteso.txt tabelle_orig_tutte.txt > mancanti.txt
if [[ -s mancanti.txt ]]; then echo "   assenti in $ORIG (si saltano):"; sed 's/^/     /' mancanti.txt; fi
echo "   tabelle di NocoBase che restano nell'archivio: $(comm -13 elenco_atteso.txt tabelle_orig_tutte.txt | wc -l)"
# tabelle di collegamento create da NocoBase con nome casuale (t_xxx): a quale collezione servono
echo "SELECT collection_name, name, JSON_UNQUOTE(JSON_EXTRACT(options,'\$.through')) FROM fields
      WHERE JSON_EXTRACT(options,'\$.through') LIKE '\"t\\_%';" | q "$ORIG" > collegamenti_t.tsv || true
if [[ -s collegamenti_t.tsv ]]; then echo "   tabelle di collegamento di NocoBase (da valutare):"; sed 's/^/     /' collegamenti_t.tsv; fi
N=$(wc -l < elenco_tabelle.txt)
echo "   $N tabelle (elenco in $CARTELLA/elenco_tabelle.txt)"
paste -sd " " elenco_tabelle.txt | fold -s -w 110 | sed "s/^/   /"

echo "== 2. Conflitti di nome con $DEST"
echo "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA='$DEST';" | q "" | sort > tabelle_dest.txt
sort elenco_tabelle.txt > tabelle_orig.txt
comm -12 tabelle_orig.txt tabelle_dest.txt > conflitti.txt
if [[ -s conflitti.txt ]]; then
  echo "   ATTENZIONE: queste tabelle esistono già in $DEST:"; sed 's/^/     /' conflitti.txt
  [[ "${CONFERMA:-0}" == 1 ]] && { echo "   Mi fermo: mandami conflitti.txt."; exit 2; }
else
  echo "   nessuno"
fi

echo "== 3. Righe per tabella in $ORIG"
: > conteggi_orig.tsv
while read -r t; do
  printf '%s\t%s\n' "$t" "$(echo "SELECT COUNT(*) FROM \`$t\`;" | q "$ORIG")" >> conteggi_orig.tsv
done < elenco_tabelle.txt
awk -F'\t' '{s+=$2} END {print "   righe totali:", s}' conteggi_orig.tsv
echo "   trigger: $(echo "SELECT COUNT(*) FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA='$ORIG';" | q "")"

if [[ "${CONFERMA:-0}" != 1 ]]; then
  echo; echo "Prova finita, nulla è stato scritto. Mandami il contenuto di $CARTELLA (o il .tgz qui sotto)."
  tar czf "$CARTELLA.tgz" -C "$(dirname "$CARTELLA")" "$(basename "$CARTELLA")"; echo "   $CARTELLA.tgz"
  exit 0
fi

echo "== 4. Copie di sicurezza dei due database"
dump --single-transaction --routines --triggers --events "$ORIG" | gzip > "copia_${ORIG}_$DATA.sql.gz"
dump --single-transaction --routines --triggers --events "$DEST" | gzip > "copia_${DEST}_$DATA.sql.gz"
ls -lh copia_*.sql.gz

echo "== 5. Copia di tabelle, dati e trigger in $DEST"
# --skip-add-drop-table: se una tabella esistesse già la copia si ferma invece di cancellarla
dump --single-transaction --skip-add-drop-table --triggers --set-gtid-purged=OFF "$ORIG" $(tr '\n' ' ' < elenco_tabelle.txt) \
  | sed -E 's/DEFINER=`[^`]+`@`[^`]+`//g' > tabelle_dati.sql
q "$DEST" < tabelle_dati.sql
echo "   fatto"

echo "== 6. Controllo: stesse righe in $DEST"
diff_ok=1
while IFS=$'\t' read -r t n; do
  m=$(echo "SELECT COUNT(*) FROM \`$t\`;" | q "$DEST")
  [[ "$n" == "$m" ]] || { echo "   DIVERSA: $t ($ORIG $n, $DEST $m)"; diff_ok=0; }
done < conteggi_orig.tsv
echo "   trigger in $DEST: $(echo "SELECT COUNT(*) FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA='$DEST';" | q "")"
if [[ $diff_ok == 1 ]]; then
  echo "   tutte le $N tabelle hanno le stesse righe: FUSIONE RIUSCITA"
else
  echo "   CONTROLLO NON RIUSCITO: AURA continua a usare $ORIG finché non risolviamo (mandami l'uscita)."
  exit 3
fi
echo; echo "Prossimo passo: LEGGIMI_fusione.md, parte C (AURA sul database unico)."
