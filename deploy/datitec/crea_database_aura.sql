-- =====================================================================
-- crea_database_aura.sql - database di AURA nel MySQL già presente sul server
--
-- Esecuzione (CONTENITORE = nome del contenitore di MySQL sul server):
--   read -rs -p "Password MySQL di aura: " P; echo
--   sed "s|SOSTITUIRE_CON_PASSWORD_GENERATA|$P|" crea_database_aura.sql | \
--     sudo docker exec -i CONTENITORE sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t'
--   unset P
-- Si può rieseguire (IF NOT EXISTS; GRANT non duplica). Poi si eseguono in ordine le migrazioni deploy/k8s/sql/.
-- L'host '%' serve perché AURA si collega dalla rete Docker (172.x): si può restringere a '172.%'.
-- =====================================================================

CREATE DATABASE IF NOT EXISTS aura CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'aura'@'%' IDENTIFIED BY 'SOSTITUIRE_CON_PASSWORD_GENERATA';

GRANT ALL PRIVILEGES ON aura.* TO 'aura'@'%';

-- Verifica: il database aura vuoto e i permessi dell'utente
SELECT SCHEMA_NAME, DEFAULT_COLLATION_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME = 'aura';
SHOW GRANTS FOR 'aura'@'%';
