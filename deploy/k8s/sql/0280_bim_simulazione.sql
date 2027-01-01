-- AURA – Simulazione 4D e 5D (31/12/2026, migrazione 0280; progettazione/aura_bim_simulazione.md).
--
-- bim_simulazioni: una per contratto. bim_simulazioni_attivita: le attività del cronoprogramma collegate, con il loro tipo.
-- bim_simulazioni_elementi: per ogni attività e modello, la regola e gli elementi scelti (GUID). Tabelle nuove e vuote: si può rilanciare.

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

-- la collazione delle chiavi deve essere quella di enti.id e bim_modelli.id
SET @coll := (SELECT COLLATION_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id');
SET @collm := (SELECT COLLATION_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'bim_modelli' AND COLUMN_NAME = 'id');

SET @sql := CONCAT('CREATE TABLE IF NOT EXISTS bim_simulazioni (
  id CHAR(36) COLLATE ', @coll, ' PRIMARY KEY,
  ente_id CHAR(36) COLLATE ', @coll, ' NOT NULL,
  contratto_id BIGINT NOT NULL COMMENT ''contratti.id (tabelle dei dati)'',
  versione INT NOT NULL DEFAULT 1 COMMENT ''Cresce a ogni modifica'',
  creato_da VARCHAR(255) NULL,
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  modificato_da VARCHAR(255) NULL,
  aggiornato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_bim_simulazioni (ente_id, contratto_id),
  CONSTRAINT fk_bim_simulazioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=', @coll, ' COMMENT=''Simulazione 4D dei lavori di un contratto. [AURA 0260]''');
PREPARE s FROM @sql; EXECUTE s; DEALLOCATE PREPARE s;

SET @sql := CONCAT('CREATE TABLE IF NOT EXISTS bim_simulazioni_attivita (
  id CHAR(36) COLLATE ', @coll, ' PRIMARY KEY,
  simulazione_id CHAR(36) COLLATE ', @coll, ' NOT NULL,
  attivita_id CHAR(36) NOT NULL COMMENT ''esec_attivita.id quando si e collegata'',
  codice VARCHAR(40) NOT NULL COMMENT ''Con il nome ritrova l attivita in un cronoprogramma nuovo'',
  nome VARCHAR(500) NOT NULL,
  tipo VARCHAR(12) NOT NULL DEFAULT ''costruzione'' COMMENT ''costruzione, demolizione, provvisorio, solo_tempo'',
  eliminato_il DATETIME NULL,
  KEY ix_bim_simulazioni_attivita (simulazione_id, eliminato_il),
  CONSTRAINT fk_bim_simulazioni_attivita FOREIGN KEY (simulazione_id) REFERENCES bim_simulazioni (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=', @coll, ' COMMENT=''Attivita del cronoprogramma collegate al modello. [AURA 0260]''');
PREPARE s FROM @sql; EXECUTE s; DEALLOCATE PREPARE s;

SET @sql := CONCAT('CREATE TABLE IF NOT EXISTS bim_simulazioni_elementi (
  id CHAR(36) COLLATE ', @coll, ' PRIMARY KEY,
  collegamento_id CHAR(36) COLLATE ', @coll, ' NOT NULL,
  modello_id CHAR(36) COLLATE ', @collm, ' NOT NULL,
  versione_id CHAR(36) NULL COMMENT ''bim_versioni.id dell ultima modifica'',
  filtri JSON NULL COMMENT ''La regola: filtri di BIM -> Esplora'',
  modo VARCHAR(10) NOT NULL DEFAULT ''tutti'' COMMENT ''tutti i filtri o uno'',
  guid JSON NOT NULL COMMENT ''Elementi scelti a mano o presi dal computo'',
  eliminato_il DATETIME NULL,
  KEY ix_bim_simulazioni_elementi (collegamento_id, eliminato_il),
  KEY ix_bim_simulazioni_elementi_modello (modello_id),
  CONSTRAINT fk_bim_simulazioni_elementi FOREIGN KEY (collegamento_id) REFERENCES bim_simulazioni_attivita (id) ON DELETE CASCADE,
  CONSTRAINT fk_bim_simulazioni_modello FOREIGN KEY (modello_id) REFERENCES bim_modelli (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=', @coll, ' COMMENT=''Elementi dei modelli per ogni attivita della simulazione. [AURA 0260]''');
PREPARE s FROM @sql; EXECUTE s; DEALLOCATE PREPARE s;

SELECT t.nome AS tabella, IF(i.TABLE_NAME IS NULL, 'MANCA', 'OK') AS esito
FROM (SELECT 'bim_simulazioni' AS nome UNION ALL SELECT 'bim_simulazioni_attivita' UNION ALL SELECT 'bim_simulazioni_elementi') t
LEFT JOIN information_schema.TABLES i ON i.TABLE_SCHEMA = DATABASE() AND i.TABLE_NAME = t.nome;
