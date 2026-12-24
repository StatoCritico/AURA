-- AURA - Quadro economico prima dell'appalto, incarichi del quadro e prezzario del contratto (24/12/2026).
--
-- 1. quadri_economici: il contratto può mancare (il quadro si scrive prima dell'appalto e si collega dopo); oggetto e CUP;
-- 2. quadri_contratti: i contratti (incarichi, servizi) pagati con le somme a disposizione del quadro di un altro contratto,
--    con la voce e la parte che lo riguarda;
-- 3. contratti.prezzario_id: il prezzario applicabile (prezzari.id), per affidamenti, accordi quadro, gare e applicativi.
--    Colonna NULL come le altre aggiunte da AURA (0120); senza chiave esterna: AURA non cancella mai un prezzario usato.
--
-- Dopo la 0171 e la 0172. Rieseguibile: ogni passo controlla che cosa c'è già.

-- Sicurezza: va eseguito sul database di AURA, mai sul vecchio database `nocobase` (l'archivio).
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
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella)
     AND NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND COLUMN_NAME = colonna) THEN
    SET @aura_sql = CONCAT('ALTER TABLE `', tabella, '` ADD COLUMN `', colonna, '` ', definizione);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;

-- 1. il quadro senza contratto
ALTER TABLE quadri_economici MODIFY contratto_id BIGINT NULL;
CALL aura_aggiungi_colonna('quadri_economici', 'oggetto', 'VARCHAR(255) NULL COMMENT ''Del lavoro, finché il quadro non ha un contratto''');
CALL aura_aggiungi_colonna('quadri_economici', 'cup', 'VARCHAR(15) NULL');

-- 2. incarichi e servizi del quadro
CREATE TABLE IF NOT EXISTS quadri_contratti (
    id             VARCHAR(36) NOT NULL PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    contratto_id   BIGINT NOT NULL COMMENT 'Contratto del quadro (di solito i lavori)',
    collegato_id   BIGINT NOT NULL COMMENT 'Contratto pagato con le somme a disposizione',
    voce           VARCHAR(20) NULL COMMENT 'quadri_voci.codice; vuota = la propone AURA dal ruolo',
    percentuale    DECIMAL(5,2) NOT NULL DEFAULT 100 COMMENT 'Parte del contratto che riguarda questo quadro',
    escluso        TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Tolto dall''ufficio: non si ripropone',
    creato_da      VARCHAR(150) NULL,
    updated_at     DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_quadri_contratti (ente_id, contratto_id, collegato_id),
    CONSTRAINT fk_quadri_contratti_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Incarichi e servizi nel quadro economico. [AURA 0178]';

-- 3. il prezzario applicabile
CALL aura_aggiungi_colonna('contratti', 'prezzario_id', 'CHAR(36) NULL COMMENT ''Prezzario applicabile (prezzari.id). [AURA 0178]''');
DROP PROCEDURE aura_aggiungi_colonna;

-- Un'installazione nuova può non avere ancora la tabella dei contratti: la colonna la dà come MANCA e la aggiunge una seconda esecuzione.
SELECT t.cosa, IF(t.presente, 'OK', 'MANCA') AS esito FROM (
  SELECT 'quadri_contratti' AS cosa, EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'quadri_contratti') AS presente
  UNION ALL SELECT 'quadri_economici.contratto_id facoltativo', EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'quadri_economici' AND COLUMN_NAME = 'contratto_id' AND IS_NULLABLE = 'YES')
  UNION ALL SELECT 'quadri_economici.oggetto', EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'quadri_economici' AND COLUMN_NAME = 'oggetto')
  UNION ALL SELECT 'contratti.prezzario_id', EXISTS (SELECT 1 FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'prezzario_id')) t;
