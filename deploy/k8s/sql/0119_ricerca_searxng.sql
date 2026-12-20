-- AURA - Ricerca web con SearXNG (20/12/2026, Archivi -> Ricerca web).
--
-- SearXNG e' un metamotore di ricerca libero (AGPL-3.0) che gira in un contenitore sul server
-- dell'ente (servizio `searxng` di docker compose, profilo `ricerca`): gratuito, senza chiave.
--   spec_impostazioni.ricerca_indirizzo               indirizzo del server SearXNG (es.
--                                                     http://searxng:8080); lo imposta solo
--                                                     l'amministratore dell'ente perche' puo' stare
--                                                     nella rete interna di Docker
--   spec_impostazioni.ricerca_searxng_chiave_cifrata  chiave facoltativa (server protetto da un
--                                                     proxy), cifrata con CHIAVE_CIFRATURA
-- Il motore si sceglie con spec_impostazioni.ricerca_provider = 'searxng' (VARCHAR(20), nessuna
-- modifica). Colonne nuove e facoltative: si puo' rilanciare (ogni colonna si aggiunge solo se manca).

-- Sicurezza: va eseguito sul database di AURA, mai sul vecchio database `nocobase`.
DROP PROCEDURE IF EXISTS aura_non_su_nocobase;
DELIMITER $$
CREATE PROCEDURE aura_non_su_nocobase()
BEGIN
  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;
END$$
DELIMITER ;
CALL aura_non_su_nocobase();
DROP PROCEDURE aura_non_su_nocobase;

DROP PROCEDURE IF EXISTS aura_aggiungi_colonna;
DELIMITER $$
CREATE PROCEDURE aura_aggiungi_colonna(IN tabella VARCHAR(64), IN colonna VARCHAR(64), IN definizione VARCHAR(500))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND COLUMN_NAME = colonna) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD COLUMN ', colonna, ' ', definizione);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;

CALL aura_aggiungi_colonna('spec_impostazioni', 'ricerca_indirizzo', 'VARCHAR(500) NULL AFTER ricerca_max_risultati');
CALL aura_aggiungi_colonna('spec_impostazioni', 'ricerca_searxng_chiave_cifrata', 'TEXT NULL AFTER ricerca_indirizzo');
DROP PROCEDURE aura_aggiungi_colonna;

-- Verifica: le due colonne
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'spec_impostazioni'
  AND COLUMN_NAME IN ('ricerca_indirizzo', 'ricerca_searxng_chiave_cifrata');
