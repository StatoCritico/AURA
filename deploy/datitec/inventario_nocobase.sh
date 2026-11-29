#!/usr/bin/env bash
# =====================================================================================================
# inventario_nocobase.sh — fotografia in SOLA LETTURA del database `nocobase` su datitec, per progettare la
# fusione con il database di AURA (decisione dell'utente del 29/11/2026: un solo database per AURA).
# AURA, 29/11/2026. Non legge i dati delle tabelle (solo struttura, conteggi, trigger, utenti e permessi),
# non scrive nulla nel database, non stampa password.
#
# Uso su datitec (ssh biancop@docker-app1-rn.auslromagna.it):
#   bash inventario_nocobase.sh
# Produce in ~/inventario_aura_<data>/:
#   01_tabelle.tsv        tabella, righe (stima InnoDB e conteggio esatto per le tabelle di dominio), motore, collazione
#   02_schema.sql         struttura di tutte le tabelle e dei trigger (mysqldump --no-data), senza dati
#   03_trigger.tsv        trigger: nome, tabella, evento, momento
#   04_colonne.tsv        tabella, colonna, tipo, nullabile, predefinito, chiave, commento
#   05_collezioni.tsv     collezioni registrate in NocoBase: nome, titolo, chi l'ha creata (SQL o NocoBase), campi
#   06_utenti_mysql.txt   utenti MySQL e permessi sul database nocobase (solo nomi e GRANT, mai password)
#   07_contenitori.txt    contenitori Docker e immagini di NocoBase e del servizio documenti
# e l'archivio ~/inventario_aura_<data>.tgz da copiare sul PC:
#   scp biancop@docker-app1-rn.auslromagna.it:inventario_aura_<data>.tgz .
# =====================================================================================================
set -euo pipefail
OGGI=$(date +%F)
DIR="$HOME/inventario_aura_$OGGI"
CNT=${MYSQL_CONTENITORE:-nocobase-mysql-1}
DB=${MYSQL_DB:-nocobase}
mkdir -p "$DIR"

q() {  # query in sola lettura con la password dal contenitore (mai a schermo)
  sudo docker exec -i "$CNT" sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -N -B "$0"' "$DB" 2>/dev/null
}

echo "1/7 tabelle e conteggi"
{
  echo -e "tabella\trighe_stimate\tmotore\tcollazione"
  echo "SELECT TABLE_NAME, TABLE_ROWS, ENGINE, TABLE_COLLATION FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_NAME;" | q
} > "$DIR/01_tabelle.tsv"
# conteggio esatto per le tabelle senza le tabelle di sistema di NocoBase (che hanno nomi noti)
SISTEMA='^(users|roles|rolesUsers|uiSchemas|uiSchemaTreePath|uiSchemaServerHooks|uiRoutes|desktopRoutes|mobileRoutes|collections|fields|collectionCategories|collectionCategory|applicationPlugins|applicationVersion|attachments|systemSettings|tokenBlacklist|tokenControlConfig|issuedTokens|verifications|verificationsProviders|authenticators|usersAuthenticators|workflows|flow_nodes|executions|jobs|userWorkflowTasks|dataSources|dataSourcesCollections|dataSourcesFields|dataSourcesRoles|dataSourcesRolesResources|dataSourcesRolesResourcesActions|dataSourcesRolesResourcesScopes|rolesResources|rolesResourcesActions|rolesResourcesScopes|apiKeys|storages|customRequests|customRequestsRoles|themeConfig|iframeHtml|localizationTexts|localizationTranslations|sequences|blockTemplates|flowModels|flowModelTreePath|aiEmployees|aiConversations|aiMessages|llmServices|notification.*|async_tasks|departments.*|.*_logs?)$'
{
  echo -e "tabella\trighe_esatte"
  for t in $(echo "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE='BASE TABLE' ORDER BY 1;" | q); do
    if [[ ! "$t" =~ $SISTEMA ]]; then
      echo -e "$t\t$(echo "SELECT COUNT(*) FROM \`$t\`;" | q)"
    fi
  done
} > "$DIR/01_conteggi_dominio.tsv"

echo "2/7 struttura (senza dati)"
sudo docker exec "$CNT" sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --no-data --routines --triggers --skip-comments "$0"' "$DB" 2>/dev/null > "$DIR/02_schema.sql"

echo "3/7 trigger"
{
  echo -e "trigger\ttabella\tevento\tmomento"
  echo "SELECT TRIGGER_NAME, EVENT_OBJECT_TABLE, EVENT_MANIPULATION, ACTION_TIMING FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE() ORDER BY 2,1;" | q
} > "$DIR/03_trigger.tsv"

echo "4/7 colonne"
{
  echo -e "tabella\tcolonna\ttipo\tnullabile\tpredefinito\tchiave\tcommento"
  echo "SELECT TABLE_NAME, COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, IFNULL(COLUMN_DEFAULT,''), COLUMN_KEY, REPLACE(COLUMN_COMMENT, '\t', ' ') FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() ORDER BY TABLE_NAME, ORDINAL_POSITION;" | q
} > "$DIR/04_colonne.tsv"

echo "5/7 collezioni di NocoBase"
{
  echo -e "collezione\ttitolo\tmodello\tcampi"
  echo "SELECT c.name, IFNULL(JSON_UNQUOTE(JSON_EXTRACT(c.options,'$.title')),''), IFNULL(JSON_UNQUOTE(JSON_EXTRACT(c.options,'$.template')),''), (SELECT COUNT(*) FROM fields f WHERE f.collectionName = c.name) FROM collections c ORDER BY c.name;" | q || echo "(tabella collections non leggibile)"
} > "$DIR/05_collezioni.tsv"

echo "6/7 utenti MySQL e permessi (senza password)"
{
  echo "SELECT CONCAT(user,'@',host) FROM mysql.user ORDER BY 1;" | q
  echo "---"
  for u in $(echo "SELECT CONCAT('''',user,'''@''',host,'''') FROM mysql.user WHERE user NOT IN ('mysql.sys','mysql.session','mysql.infoschema');" | q); do
    echo "SHOW GRANTS FOR $u;" | q | grep -i -E "nocobase|\*\.\*" || true
  done
} > "$DIR/06_utenti_mysql.txt"

echo "7/7 contenitori"
sudo docker ps --format '{{.Names}}\t{{.Image}}\t{{.Status}}' > "$DIR/07_contenitori.txt"

tar -czf "$DIR.tgz" -C "$HOME" "$(basename "$DIR")"
echo
echo "Fatto: $DIR.tgz"
echo "Tabelle: $(($(wc -l < "$DIR/01_tabelle.tsv") - 1)) · tabelle di dominio contate: $(($(wc -l < "$DIR/01_conteggi_dominio.tsv") - 1)) · trigger: $(($(wc -l < "$DIR/03_trigger.tsv") - 1))"
echo "Copialo sul PC con: scp biancop@docker-app1-rn.auslromagna.it:$(basename "$DIR").tgz ."
