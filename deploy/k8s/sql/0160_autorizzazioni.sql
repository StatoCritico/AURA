-- AURA – Manutenzione (23/12/2026, migrazione 0160): titoli di AUA e scarichi di ogni sede
-- (common/manutenzione/autorizzazioni.py). Tabella nuova, nessun dato esistente cambia: si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS mt_autorizzazioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  materia VARCHAR(20) NOT NULL COMMENT 'aua = AUA ed emissioni; scarichi = Scarichi, fosse e pozzi',
  tipo VARCHAR(100) NOT NULL COMMENT 'Es. AUA, adesione ad autorizzazione generale, concessione',
  oggetto VARCHAR(255) NULL COMMENT 'Oggetto',
  ente VARCHAR(100) NULL COMMENT 'Es. Arpae, Comune, INAIL, Regione',
  stato VARCHAR(20) NOT NULL DEFAULT 'da presentare' COMMENT 'Stato',
  data_presentazione DATE NULL COMMENT 'Presentata il',
  protocollo VARCHAR(100) NULL COMMENT 'Protocollo della domanda',
  atto VARCHAR(100) NULL COMMENT 'Numero dell''autorizzazione',
  data_rilascio DATE NULL COMMENT 'Rilasciata il',
  durata_mesi SMALLINT NULL COMMENT 'Es. 180 per l''AUA (15 anni)',
  scadenza DATE NULL COMMENT 'Se manca: rilascio + durata; si può correggere',
  anticipo_mesi SMALLINT NULL COMMENT 'Mesi prima della scadenza entro cui chiedere il rinnovo (6 per l''AUA)',
  termine_rinnovo DATE NULL COMMENT 'Scadenza meno l''anticipo; senza anticipo è la scadenza',
  titolare VARCHAR(100) NULL COMMENT 'Se diverso dall''ente (es. gestore del calore)',
  referente VARCHAR(100) NULL COMMENT 'Referente',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  KEY ix_mt_autorizzazioni_sede_id (sede_id),
  CONSTRAINT fk_mt_autorizzazioni_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_autorizzazioni_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_autorizzazioni_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_autorizzazioni_termine_rinnovo (termine_rinnovo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Autorizzazioni e pratiche [AURA manutenzione]';

-- Verifica
SELECT 'mt_autorizzazioni' AS tabella, COUNT(*) AS righe FROM mt_autorizzazioni;
