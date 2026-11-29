-- =====================================================================
-- crea_database_aura.sql - database proprio di AURA nel MySQL di NocoBase su datitec
-- AUSL della Romagna - Dipartimento Tecnico (29/11/2026)
--
-- AURA usa due database dello stesso MySQL (contenitore nocobase-mysql-1, MySQL 8.4, porta 3307):
--   nocobase  tabelle reali di patrimonio e contratti: solo i permessi di permessi_nocobase.sql;
--   aura      tabelle proprie (utenti, gruppi, atti, fasi, visure...): questo file.
-- Lo stesso utente MySQL `aura` per entrambi. Su `aura` ha tutti i permessi (crea le sue tabelle
-- con le migrazioni deploy/k8s/sql/), su `nocobase` NO: lì valgono solo le GRANT tabella per tabella.
--
-- Esecuzione (prima permessi_nocobase.sql non serve: l'utente si crea qui):
--   read -rs -p "Password MySQL di aura: " P; echo
--   sed "s|SOSTITUIRE_CON_PASSWORD_GENERATA|$P|" crea_database_aura.sql | \
--     sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t'
--   unset P
-- Si può rieseguire (IF NOT EXISTS; GRANT non duplica). Non tocca il database nocobase.
-- L'host '%' serve perché AURA si collega dalla rete Docker di datitec (172.x): si può restringere
-- a '172.%' dopo aver visto da dove arriva (SELECT host FROM information_schema.PROCESSLIST).
-- =====================================================================

CREATE DATABASE IF NOT EXISTS aura CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'aura'@'%' IDENTIFIED BY 'SOSTITUIRE_CON_PASSWORD_GENERATA';

GRANT ALL PRIVILEGES ON aura.* TO 'aura'@'%';

-- Verifica: il database aura vuoto e i permessi dell'utente (su nocobase per ora nessuno)
SELECT SCHEMA_NAME, DEFAULT_COLLATION_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME = 'aura';
SHOW GRANTS FOR 'aura'@'%';
