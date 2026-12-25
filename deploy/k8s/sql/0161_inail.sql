-- AURA – Manutenzione (24/12/2026, migrazione 0161): pratiche INAIL (portale CIVA) di ogni sede o padiglione
-- (common/manutenzione/inail.py). Tabella nuova, nessun dato esistente cambia: si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS mt_inail_pratiche (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  riguarda VARCHAR(60) NOT NULL COMMENT 'Riguarda',
  tipo VARCHAR(60) NOT NULL COMMENT 'Pratica',
  oggetto VARCHAR(255) NULL COMMENT 'Es. centrale termica del padiglione B, 2 caldaie',
  matricola VARCHAR(100) NULL COMMENT 'Anche ex ISPESL, ANCC o ENPI; più matricole separate da virgola',
  codice_impianto VARCHAR(60) NULL COMMENT 'Facoltativo: codice nel gestionale tecnico dell''ente',
  stato VARCHAR(30) NOT NULL DEFAULT 'in corso' COMMENT 'Stato',
  data DATE NULL COMMENT 'Presentata il',
  protocollo VARCHAR(100) NULL COMMENT 'Numero della pratica o ricevuta CIVA',
  impianto_termico_id BIGINT UNSIGNED NULL COMMENT 'L''impianto termico di CRITER da cui è nata la riga',
  data_esito DATE NULL COMMENT 'Data dell''esito',
  termine DATE NULL COMMENT 'Entro quando presentarla, integrarla o avere risposta. Prima verifica: se manca, 45 giorni dalla richiesta',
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
  KEY ix_mt_inail_pratiche_sede_id (sede_id),
  CONSTRAINT fk_mt_inail_pratiche_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_inail_pratiche_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_inail_pratiche_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_inail_pratiche_termine (termine)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Pratiche INAIL (CIVA) [AURA manutenzione]';

-- Verifica
SELECT 'mt_inail_pratiche' AS tabella, COUNT(*) AS righe FROM mt_inail_pratiche;
