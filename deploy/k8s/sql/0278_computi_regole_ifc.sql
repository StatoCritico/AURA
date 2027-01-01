-- AURA – Computo dal modello IFC (31/12/2026, migrazione 0278; progettazione/aura_computi_ifc_chat.md).
--
-- contab_computi_regole: quali elementi di un modello IFC, quale quantità scritta nel modello e quale voce di prezzario. Sono dell'ente e
-- si riusano in tutti i computi. Tabella nuova e vuota: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS contab_computi_regole (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  nome VARCHAR(200) NOT NULL,
  filtri JSON NOT NULL COMMENT 'Filtri di BIM -> Esplora: [{campo, op, valore}]',
  modo VARCHAR(10) NOT NULL DEFAULT 'tutti' COMMENT 'tutti i filtri o uno',
  misura JSON NOT NULL COMMENT 'tipo, campo, grandezza, fattore, fattore_um, percentuale, detrazione',
  raggruppa VARCHAR(10) NOT NULL DEFAULT 'elemento' COMMENT 'elemento, piano, tipo',
  categoria VARCHAR(255) NULL COMMENT 'Categoria del computo',
  prezzario_id CHAR(36) NULL COMMENT 'prezzari.id da cui si è scelta la voce',
  voce_codice VARCHAR(80) NOT NULL,
  voce_chiave VARCHAR(80) NOT NULL COMMENT 'Codice senza edizione: ritrova la voce negli altri prezzari',
  voce_descrizione VARCHAR(500) NULL,
  voce_um VARCHAR(30) NULL,
  versione INT NOT NULL DEFAULT 1 COMMENT 'Cresce a ogni salvataggio',
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_computi_regole_ente (ente_id, eliminato_il),
  CONSTRAINT fk_contab_computi_regole_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Regole per il computo dal modello IFC. [AURA 0258]';

SELECT 'contab_computi_regole' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contab_computi_regole'),
          'OK', 'MANCA') AS esito;
