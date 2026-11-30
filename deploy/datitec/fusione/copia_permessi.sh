#!/usr/bin/env bash
# AURA - fusione (29/11/2026): dà agli utenti MySQL dei servizi collegati (es. flussi_patrimonio
# delle copie notturne) sul database `aura` gli stessi permessi che hanno su `nocobase`, tabella per
# tabella. Non tocca password né permessi su `nocobase`. Esclusi root e aura (che ha già tutto su aura).
#   bash copia_permessi.sh            # mostra i GRANT che darebbe (in permessi_aura.sql)
#   CONFERMA=1 bash copia_permessi.sh # li applica
set -euo pipefail
CONT=${CONT:-nocobase-mysql-1}
cd "$HOME"  # il file dei GRANT si scrive nella cartella personale (/srv/aura è di root)
q() { sudo docker exec -i "$CONT" sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" -N -B' 2>/dev/null; }

: > permessi_aura.sql
echo "SELECT CONCAT('''',user,'''@''',host,'''') FROM mysql.user WHERE user NOT IN
      ('root','aura','mysql.sys','mysql.session','mysql.infoschema','debian-sys-maint');" | q | while read -r u; do
  echo "SHOW GRANTS FOR $u;" | q | grep -F '`nocobase`' | grep -v '^GRANT USAGE' \
    | sed 's/`nocobase`/`aura`/; s/$/;/' >> permessi_aura.sql || true
done
echo "== GRANT da dare su aura ($(wc -l < permessi_aura.sql), in $HOME/permessi_aura.sql):"; cat permessi_aura.sql
if [[ "${CONFERMA:-0}" == 1 && -s permessi_aura.sql ]]; then
  q < permessi_aura.sql && echo "== applicati"
fi
