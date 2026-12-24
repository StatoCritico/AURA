-- AURA – Contabilità (23/12/2026, migrazione 0170): file XPWE, stati di avanzamento, certificati di pagamento.
--
-- AURA non tiene la contabilità dei lavori: archivia i file XPWE di PriMus, ne ricava i SAL (importi progressivi) e
-- produce i certificati di pagamento. Modello: common/contabilita/modelli.py. `contratto_id` = contratti.id, `ordine_id` =
-- ordini_lavoro.id, senza chiave esterna come in bozze e proposte. Set di caratteri e collazione del database, come enti.
-- Le righe tolte dall'utente si segnano con `eliminato_il`. Rieseguibile: nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS contab_file (
  id CHAR(36) NOT NULL PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NULL COMMENT 'contratti.id; vuoto: file senza contratto',
  ordine_id CHAR(36) NULL COMMENT 'ordini_lavoro.id, per gli OdL con contabilità propria',
  tipo VARCHAR(12) NOT NULL DEFAULT 'computo' COMMENT 'computo, contabilita, variante',
  titolo VARCHAR(255) NULL,
  nome_file VARCHAR(255) NOT NULL,
  percorso VARCHAR(400) NOT NULL COMMENT 'Nell''archivio dell''app',
  sha256 VARCHAR(64) NOT NULL,
  dimensione BIGINT NOT NULL,
  data_documento DATE NULL,
  totale DECIMAL(16,2) NULL COMMENT 'Lordo, somma degli importi delle voci',
  riepilogo JSON NULL,
  avvisi JSON NULL,
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_file_contratto_id (contratto_id),
  CONSTRAINT fk_contab_file_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='File XPWE archiviati. [AURA 0170]';

CREATE TABLE IF NOT EXISTS contab_sal (
  id CHAR(36) NOT NULL PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL,
  ordine_id CHAR(36) NULL,
  numero SMALLINT NOT NULL COMMENT 'Unico per contratto o OdL fra i non eliminati: lo controlla l''API',
  data DATE NULL COMMENT 'Lavori a tutto il',
  file_id CHAR(36) NULL COMMENT 'contab_file.id; vuoto se scritto a mano',
  criterio JSON NULL COMMENT 'Come si è ricavato dal file e riscontro con la stampa',
  lavori_lordo DECIMAL(16,2) NULL COMMENT 'Soggetti a ribasso, progressivi',
  ribasso DECIMAL(9,5) NULL COMMENT 'Percentuale',
  lavori_netto DECIMAL(16,2) NULL,
  sicurezza DECIMAL(16,2) NULL,
  altri_non_ribassabili DECIMAL(16,2) NULL,
  totale DECIMAL(16,2) NULL COMMENT 'Netto + sicurezza + altri, IVA esclusa',
  ripartizione JSON NULL COMMENT '[{voce, importo, aliquota_iva}]',
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_sal_contratto_id (contratto_id),
  CONSTRAINT fk_contab_sal_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Stati di avanzamento, importi progressivi. [AURA 0170]';

CREATE TABLE IF NOT EXISTS contab_certificati (
  id CHAR(36) NOT NULL PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  contratto_id BIGINT NOT NULL,
  ordine_id CHAR(36) NULL,
  sal_id CHAR(36) NULL COMMENT 'contab_sal.id',
  numero SMALLINT NOT NULL,
  data DATE NULL,
  stato VARCHAR(12) NOT NULL DEFAULT 'bozza' COMMENT 'bozza, emesso, annullato',
  dati JSON NULL COMMENT 'Valori scelti dall''utente',
  calcolo JSON NULL COMMENT 'Passaggi del conto, fissati all''emissione',
  importo DECIMAL(16,2) NULL COMMENT 'Credito dell''impresa, IVA esclusa',
  iva DECIMAL(16,2) NULL,
  totale DECIMAL(16,2) NULL,
  ritenuta DECIMAL(16,2) NULL COMMENT '0,50% progressiva',
  recupero_anticipazione DECIMAL(16,2) NULL COMMENT 'Progressivo',
  emesso_il DATETIME NULL,
  emesso_da VARCHAR(150) NULL,
  note TEXT NULL,
  creato_da VARCHAR(150) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  eliminato_il DATETIME NULL,
  KEY ix_contab_certificati_contratto_id (contratto_id),
  CONSTRAINT fk_contab_certificati_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Certificati di pagamento. [AURA 0170]';

CREATE TABLE IF NOT EXISTS contab_firmati (
  id CHAR(36) NOT NULL PRIMARY KEY,
  ente_id CHAR(36) NOT NULL,
  tipo VARCHAR(12) NOT NULL COMMENT 'sal, certificato, revisione',
  oggetto_id CHAR(36) NOT NULL COMMENT 'contab_sal, contab_certificati o contab_revisioni',
  nome VARCHAR(255) NOT NULL,
  percorso VARCHAR(400) NOT NULL COMMENT 'Nell''archivio dell''app',
  sha256 VARCHAR(64) NOT NULL,
  dimensione BIGINT NOT NULL,
  firme JSON NULL COMMENT 'Firmatari e controlli sulla firma',
  caricato_da VARCHAR(150) NULL,
  caricato_il DATETIME NOT NULL,
  KEY ix_contab_firmati_oggetto_id (oggetto_id),
  CONSTRAINT fk_contab_firmati_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Documenti firmati fuori da AURA e ricaricati. [AURA 0170]';

-- Controlli finali: tutte «OK»
SELECT n.tabella, IF(EXISTS (SELECT 1 FROM information_schema.TABLES t WHERE t.TABLE_SCHEMA = DATABASE()
                             AND t.TABLE_NAME = CONVERT(n.tabella USING utf8mb3)), 'OK', 'MANCA') AS esito
FROM (SELECT 'contab_file' AS tabella UNION ALL SELECT 'contab_sal' UNION ALL SELECT 'contab_certificati' UNION ALL SELECT 'contab_firmati') n;
