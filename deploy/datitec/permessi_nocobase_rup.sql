-- =====================================================================
-- permessi_nocobase_rup.sql - AURA scrive i RUP importati o aggiornati (08/12/2026)
-- (progettazione/aura_rup.md; stesse regole di permessi_nocobase.sql)
--
-- Serve SOLO se AURA usa ancora il database `nocobase` separato (NOCOBASE_DATABASE_URL non vuota
-- nel .env di AURA). Con il database unico (fusione, deploy/datitec/fusione) non serve.
--
-- Da eseguire come root dal contenitore MySQL di datitec, dalla cartella /srv/aura:
--   sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t' < deploy/datitec/permessi_nocobase_rup.sql
--
-- INSERT e UPDATE sulla tabella rup; DELETE dal 18/12/2026 solo per «Elimina RUP…»
-- dell'amministratore (doppioni: prima i contratti si riversano su un altro RUP; gli altri RUP
-- si disattivano a mano con «attivo»); nessun ALTER (la struttura della tabella non cambia: i dati
-- anagrafici stanno nel database di AURA, tabella rup_anagrafica, migrazione 0093).
-- Si può rieseguire (GRANT non duplica).
-- =====================================================================

GRANT INSERT, UPDATE, DELETE ON nocobase.rup TO 'aura'@'%';
-- il cambio di e-mail di un RUP sposta anche i suoi contratti (contratti.rup_email): permesso già dato
-- da permessi_nocobase.sql, ripetuto qui per sicurezza (GRANT non duplica)
GRANT INSERT, UPDATE ON nocobase.contratti TO 'aura'@'%';

SHOW GRANTS FOR 'aura'@'%';
