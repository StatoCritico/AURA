-- AURA – Contabilità, TOL e categorie SOA delle voci di un computo (31/12/2026, migrazione 0274; progettazione/aura_computi_controlli.md).
--
-- contab_classificazioni: che cosa ha confermato chi, e quando, per ogni articolo o categoria di un file XPWE o di una bozza. Tabella
-- nuova e vuota: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS contab_classificazioni (
  id CHAR(36) PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  oggetto VARCHAR(5) NOT NULL COMMENT 'file, bozza',
  oggetto_id CHAR(36) NOT NULL COMMENT 'contab_file.id o contab_bozze.id',
  tipo VARCHAR(4) NOT NULL COMMENT 'tol, soa',
  ambito VARCHAR(10) NOT NULL DEFAULT 'articolo' COMMENT 'articolo, categoria del computo',
  chiave CHAR(64) NOT NULL COMMENT 'Impronta dell''articolo o della categoria (common/contabilita/classificazione.py)',
  codice VARCHAR(80) NULL,
  chiave_prezzario VARCHAR(80) NULL COMMENT 'Come prezzari_voci.chiave',
  descrizione VARCHAR(500) NULL,
  capitolo VARCHAR(500) NULL,
  valore VARCHAR(10) NULL COMMENT 'TOL 1-20 o categoria OG/OS; vuoto: tolta',
  origine VARCHAR(15) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, stesso_codice, capitolo, regola, modello',
  versione INT NOT NULL DEFAULT 1,
  confermata_da VARCHAR(150) NULL,
  confermata_il DATETIME NOT NULL,
  UNIQUE KEY uq_contab_classificazioni (oggetto_id, tipo, ambito, chiave),
  KEY ix_contab_classificazioni_codice (ente_id, tipo, chiave_prezzario),
  CONSTRAINT fk_contab_classificazioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='TOL e categorie SOA delle voci dei computi. [AURA 0254]';

SELECT 'contab_classificazioni' AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contab_classificazioni'),
          'OK', 'MANCA') AS esito;
