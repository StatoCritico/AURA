-- =====================================================================
-- permessi_nocobase.sql - utente MySQL di AURA sul database NocoBase di datitec
-- AUSL della Romagna - Dipartimento Tecnico - database `nocobase` (MySQL 8.4, porta 3307)
-- (progettazione/aura_nocobase.md)
--
-- PER L'IT. Da eseguire come root dal contenitore MySQL di datitec:
--   sudo docker exec -i nocobase-mysql-1 sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" --default-character-set=utf8mb4 -t nocobase' < permessi_nocobase.sql
--
-- Stesse regole di 03_permessi.sql e flussi_patrimonio.sql:
--   - MAI permessi su nocobase.* : nel database ci sono anche le tabelle di sistema di NocoBase
--     (utenti, hash delle password, token); si danno tabella per tabella;
--   - nessun DELETE: le righe non si cancellano, si chiude valido_al;
--   - nessun CREATE, ALTER, DROP, INDEX, TRIGGER, REFERENCES: AURA non cambia la struttura.
-- Si può rieseguire (GRANT non duplica).
--
-- Password: generarla (openssl rand -base64 24), metterla al posto del segnaposto e poi in
-- OpenBao (stack-pa/aura) e in NOCOBASE_DATABASE_URL di AURA. Non scriverla in questo file.
-- L'host '%' si può restringere all'indirizzo del server di AURA (es. 'aura'@'<IP del server>').
-- =====================================================================

USE nocobase;

-- CREATE USER IF NOT EXISTS 'aura'@'%' IDENTIFIED BY 'SOSTITUIRE_CON_PASSWORD_GENERATA';

-- lettura: tutte le tabelle dello schema del patrimonio (01_struttura.sql) e quelle create da NocoBase
-- che AURA usa (rup, codici_appalti)
GRANT SELECT ON nocobase.ambiti                TO 'aura'@'%';
GRANT SELECT ON nocobase.comuni                TO 'aura'@'%';
GRANT SELECT ON nocobase.sedi                  TO 'aura'@'%';
GRANT SELECT ON nocobase.catasto               TO 'aura'@'%';
GRANT SELECT ON nocobase.padiglioni            TO 'aura'@'%';
GRANT SELECT ON nocobase.macro_categorie_asset TO 'aura'@'%';
GRANT SELECT ON nocobase.categorie_asset       TO 'aura'@'%';
GRANT SELECT ON nocobase.asset                 TO 'aura'@'%';
GRANT SELECT ON nocobase.tipi_contratto        TO 'aura'@'%';
GRANT SELECT ON nocobase.operatori             TO 'aura'@'%';
GRANT SELECT ON nocobase.contratti             TO 'aura'@'%';
GRANT SELECT ON nocobase.contratti_storico     TO 'aura'@'%';
GRANT SELECT ON nocobase.classificazioni       TO 'aura'@'%';
GRANT SELECT ON nocobase.interventi            TO 'aura'@'%';
GRANT SELECT ON nocobase.ruoli                 TO 'aura'@'%';
GRANT SELECT ON nocobase.rup                   TO 'aura'@'%';
-- codici degli appalti: tabella unica creata dal servizio di documenti (29/11/2026), sola lettura
GRANT SELECT ON nocobase.codici_appalti        TO 'aura'@'%';
GRANT SELECT ON nocobase.tipi_documento        TO 'aura'@'%';
GRANT SELECT ON nocobase.modelli               TO 'aura'@'%';
GRANT SELECT ON nocobase.richieste_documenti   TO 'aura'@'%';
GRANT SELECT ON nocobase.cartelle              TO 'aura'@'%';
GRANT SELECT ON nocobase.documenti             TO 'aura'@'%';

-- scrittura (INSERT e UPDATE, mai DELETE) solo sulle tabelle che AURA modifica
-- (common/nocobase/modelli.py, TABELLE_SCRITTE). Le colonne che AURA non scrive mai (codice e
-- progressivo dei contratti, fase e classificazione decise da Bitrix24, bitrix_id) sono comunque
-- protette dai trigger o dall'applicazione; per restringere ancora, l'IT può usare permessi per
-- colonna come per flussi_patrimonio.
GRANT INSERT, UPDATE ON nocobase.ambiti     TO 'aura'@'%';
GRANT INSERT, UPDATE ON nocobase.comuni     TO 'aura'@'%';
GRANT INSERT, UPDATE ON nocobase.sedi       TO 'aura'@'%';
GRANT INSERT, UPDATE ON nocobase.catasto    TO 'aura'@'%';
GRANT INSERT, UPDATE ON nocobase.padiglioni TO 'aura'@'%';
GRANT INSERT, UPDATE ON nocobase.operatori  TO 'aura'@'%';
GRANT INSERT, UPDATE ON nocobase.contratti  TO 'aura'@'%';
-- RUP importati da Word (08/12/2026, progettazione/aura_rup.md): nuove righe e nome, e-mail,
-- titolo, nome per i documenti, attivo; l'anagrafica (codice fiscale, nascita, U.O.) sta in AURA
GRANT INSERT, UPDATE ON nocobase.rup        TO 'aura'@'%';
-- lo storico dei contratti lo scrive il trigger trg_contratti_storico_upd con i diritti di chi
-- l'ha definito (DEFINER): ad AURA non serve INSERT su contratti_storico.

-- controllo
SHOW GRANTS FOR 'aura'@'%';
