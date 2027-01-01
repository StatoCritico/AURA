-- AURA – BIM, gestione informativa (31/12/2026, migrazione 0268; progettazione/aura_bim_informativa.md).
--
-- Obbligo e adempimenti, capitolato informativo, offerte di gestione informativa, piano e consegne dei modelli.
-- Otto tabelle nuove e vuote, con la collazione di enti.id: si può rilanciare. Righe finali: otto volte «OK».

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

-- Ogni tabella ha lo stesso insieme di caratteri di enti.id, altrimenti le chiavi esterne non si creano.
DROP PROCEDURE IF EXISTS aura_0268_crea;
DELIMITER $$
CREATE PROCEDURE aura_0268_crea(IN v_nome VARCHAR(64), IN v_colonne TEXT, IN v_commento VARCHAR(200))
BEGIN
  DECLARE v_set, v_coll VARCHAR(64);
  SELECT CHARACTER_SET_NAME, COLLATION_NAME INTO v_set, v_coll FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  SET @aura_sql = CONCAT('CREATE TABLE IF NOT EXISTS ', v_nome, ' (id CHAR(36) NOT NULL PRIMARY KEY, ente_id CHAR(36) NOT NULL, ', v_colonne,
                         ', CONSTRAINT fk_', v_nome, '_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE) ENGINE=InnoDB DEFAULT CHARSET=',
                         v_set, ' COLLATE=', v_coll, ' COMMENT=', QUOTE(CONCAT(v_commento, ' [AURA 0248]')));
  PREPARE s FROM @aura_sql; EXECUTE s; DEALLOCATE PREPARE s;
END$$
DELIMITER ;

-- Le colonne comuni: revisione (cresce a ogni salvataggio), eliminazione logica, chi e quando.
SET @aura_comuni = 'revisione INT NOT NULL DEFAULT 1,
  eliminato_il DATETIME NULL,
  creato_da VARCHAR(255) NULL,
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  modificato_da VARCHAR(255) NULL,
  aggiornato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP';

CALL aura_0268_crea('bim_informative', CONCAT('
  contratto_id BIGINT NULL COMMENT "contratti.id; vuoto: intervento senza contratto",
  oggetto VARCHAR(500) NOT NULL,
  cup VARCHAR(15) NULL,
  tipo_intervento VARCHAR(20) NULL COMMENT "nuova, esistente, manutenzione, senza_lavori",
  importo_lavori DECIMAL(15,2) NULL COMMENT "costo presunto dei lavori",
  data_avvio DATE NULL COMMENT "avvio della procedura",
  bene_culturale TINYINT(1) NULL COMMENT "vuoto: non si sa",
  gia_digitale TINYINT(1) NULL,
  docfap_2024 TINYINT(1) NULL COMMENT "procedimento avviato con il documento di fattibilità al 31/12/2024",
  volontaria TINYINT(1) NOT NULL DEFAULT 0,
  note TEXT NULL,
  ', @aura_comuni, ',
  KEY ix_bim_informative_contratto (ente_id, contratto_id)'), 'Gestione informativa di un contratto o di un intervento');

CALL aura_0268_crea('bim_inf_adempimenti', '
  ambito CHAR(36) NOT NULL COMMENT "ente, oppure bim_informative.id",
  codice VARCHAR(30) NOT NULL,
  stato VARCHAR(15) NOT NULL COMMENT "da_fare, in_corso, fatto, non_dovuto",
  data DATE NULL,
  estremi VARCHAR(255) NULL,
  persona VARCHAR(500) NULL,
  nota TEXT NULL,
  documento_id CHAR(36) NULL,
  revisione INT NOT NULL DEFAULT 1,
  modificato_da VARCHAR(255) NULL,
  aggiornato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_bim_inf_adempimenti (ente_id, ambito, codice)', 'Adempimenti della stazione appaltante');

CALL aura_0268_crea('bim_inf_capitolati', CONCAT('
  informativa_id CHAR(36) NOT NULL,
  numero INT NOT NULL,
  titolo VARCHAR(255) NOT NULL,
  stato VARCHAR(15) NOT NULL COMMENT "bozza, approvato, superato",
  sezioni JSON NOT NULL,
  livelli JSON NOT NULL COMMENT "livelli di fabbisogno informativo per classe e fase",
  ids JSON NULL COMMENT "IDS allegato, con la copia in bim_inf_documenti",
  nota TEXT NULL,
  approvato_da VARCHAR(255) NULL,
  approvato_il DATETIME NULL,
  ', @aura_comuni, ',
  UNIQUE KEY uq_bim_inf_capitolati (informativa_id, numero),
  CONSTRAINT fk_bim_inf_capitolati_informativa FOREIGN KEY (informativa_id) REFERENCES bim_informative (id) ON DELETE CASCADE'),
  'Versioni del capitolato informativo');

CALL aura_0268_crea('bim_inf_offerte', CONCAT('
  informativa_id CHAR(36) NOT NULL,
  concorrente VARCHAR(255) NOT NULL,
  risposte JSON NOT NULL COMMENT "sezione del capitolato: testo",
  affidatario TINYINT(1) NOT NULL DEFAULT 0,
  documento_id CHAR(36) NULL,
  ', @aura_comuni, ',
  KEY ix_bim_inf_offerte (informativa_id),
  CONSTRAINT fk_bim_inf_offerte_informativa FOREIGN KEY (informativa_id) REFERENCES bim_informative (id) ON DELETE CASCADE'),
  'Offerte di gestione informativa');

CALL aura_0268_crea('bim_inf_offerte_note', '
  offerta_id CHAR(36) NOT NULL,
  sezione VARCHAR(40) NOT NULL,
  commissario VARCHAR(255) NOT NULL,
  testo TEXT NOT NULL,
  utente VARCHAR(255) NOT NULL COMMENT "autore della nota in AURA",
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  aggiornato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY ix_bim_inf_offerte_note (offerta_id, sezione),
  CONSTRAINT fk_bim_inf_offerte_note_offerta FOREIGN KEY (offerta_id) REFERENCES bim_inf_offerte (id) ON DELETE CASCADE',
  'Note dei commissari sulle offerte: nessun punteggio');

CALL aura_0268_crea('bim_inf_piani', CONCAT('
  informativa_id CHAR(36) NOT NULL,
  numero INT NOT NULL,
  data DATE NULL,
  nota TEXT NULL,
  differenze JSON NOT NULL COMMENT "sezione: capitolato, offerta, nota",
  documento_id CHAR(36) NULL,
  ', @aura_comuni, ',
  UNIQUE KEY uq_bim_inf_piani (informativa_id, numero),
  CONSTRAINT fk_bim_inf_piani_informativa FOREIGN KEY (informativa_id) REFERENCES bim_informative (id) ON DELETE CASCADE'),
  'Versioni del piano di gestione informativa');

CALL aura_0268_crea('bim_inf_consegne', CONCAT('
  informativa_id CHAR(36) NOT NULL,
  titolo VARCHAR(255) NOT NULL,
  scadenza DATE NOT NULL,
  modello_id CHAR(36) NULL COMMENT "bim_modelli.id",
  versione_id CHAR(36) NULL COMMENT "bim_versioni.id, scelta a mano",
  nota TEXT NULL,
  ', @aura_comuni, ',
  KEY ix_bim_inf_consegne (informativa_id, scadenza),
  CONSTRAINT fk_bim_inf_consegne_informativa FOREIGN KEY (informativa_id) REFERENCES bim_informative (id) ON DELETE CASCADE'),
  'Consegne dei modelli previste dal piano');

CALL aura_0268_crea('bim_inf_documenti', '
  informativa_id CHAR(36) NULL,
  di VARCHAR(15) NOT NULL COMMENT "adempimento, offerta, piano, ids",
  nome VARCHAR(255) NOT NULL,
  tipo VARCHAR(100) NOT NULL,
  dimensione BIGINT NOT NULL,
  sha256 CHAR(64) NOT NULL,
  percorso VARCHAR(400) NOT NULL COMMENT "a partire dalla cartella bim",
  eliminato_il DATETIME NULL,
  creato_da VARCHAR(255) NULL,
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_bim_inf_documenti (informativa_id),
  CONSTRAINT fk_bim_inf_documenti_informativa FOREIGN KEY (informativa_id) REFERENCES bim_informative (id) ON DELETE CASCADE',
  'File della gestione informativa');

DROP PROCEDURE aura_0268_crea;
SET @aura_comuni = NULL;

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES x WHERE x.TABLE_SCHEMA = DATABASE() AND x.TABLE_NAME = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'bim_informative' AS nome UNION ALL SELECT 'bim_inf_adempimenti' UNION ALL SELECT 'bim_inf_capitolati' UNION ALL SELECT 'bim_inf_offerte'
      UNION ALL SELECT 'bim_inf_offerte_note' UNION ALL SELECT 'bim_inf_piani' UNION ALL SELECT 'bim_inf_consegne'
      UNION ALL SELECT 'bim_inf_documenti') t;
