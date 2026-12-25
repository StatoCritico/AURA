-- AURA – Manutenzione (25/12/2026, migrazione 0168): registro degli eventi della legionella, referenti delle sedi e richieste di
-- sottoscrizione (common/manutenzione/registro_eventi.py e referenti.py). Dopo la 0164. Tabelle nuove, si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS mt_legionella_eventi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  numero SMALLINT NULL COMMENT 'Progressivo nella sede: se manca lo mette AURA',
  periodo VARCHAR(60) NULL COMMENT 'Come nel registro, es. dal 28/08/2025 al 07/09/2025; se manca: la data',
  dal DATE NULL COMMENT 'Dal',
  tipo VARCHAR(30) NOT NULL COMMENT 'Tipologia',
  descrizione TEXT NOT NULL COMMENT 'Mai nomi o dati di pazienti',
  ubicazione VARCHAR(255) NULL COMMENT 'Reparto, codice del locale, torre',
  documentazione VARCHAR(255) NULL COMMENT 'Documentazione di riferimento',
  impianto_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo',
  chiuso_il DATE NULL COMMENT 'Chiuso il',
  stato VARCHAR(10) NULL COMMENT 'Stato',
  ultima_azione VARCHAR(150) NULL COMMENT 'Ultima riga',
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
  KEY ix_mt_legionella_eventi_sede_id (sede_id),
  CONSTRAINT fk_mt_legionella_eventi_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_legionella_eventi_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_legionella_eventi_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_legionella_eventi_impianto_id (impianto_id),
  CONSTRAINT fk_mt_legionella_eventi_impianto_id FOREIGN KEY (impianto_id) REFERENCES mt_acqua_impianti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Registro degli eventi [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_legionella_azioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  evento_id BIGINT UNSIGNED NOT NULL COMMENT 'Evento',
  periodo VARCHAR(60) NULL COMMENT 'Se manca: la data',
  dal DATE NULL COMMENT 'Dal',
  tipo VARCHAR(30) NOT NULL DEFAULT 'intervento correttivo' COMMENT 'Tipologia',
  descrizione TEXT NOT NULL COMMENT 'Descrizione',
  impresa VARCHAR(255) NULL COMMENT 'Ubicazione o impresa',
  documentazione VARCHAR(255) NULL COMMENT 'Documentazione di riferimento',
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
  KEY ix_mt_legionella_azioni_evento_id (evento_id),
  CONSTRAINT fk_mt_legionella_azioni_evento_id FOREIGN KEY (evento_id) REFERENCES mt_legionella_eventi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Interventi ed esiti [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_referenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  ruolo VARCHAR(50) NOT NULL DEFAULT 'classificazione dei locali medici' COMMENT 'Ruolo',
  nome VARCHAR(100) NOT NULL COMMENT 'Nome e cognome',
  qualifica VARCHAR(100) NULL COMMENT 'Es. direttore medico di presidio',
  reparto VARCHAR(100) NULL COMMENT 'Solo se firma per un reparto: come scritto nelle planimetrie',
  email VARCHAR(150) NULL COMMENT 'E-mail',
  telefono VARCHAR(40) NULL COMMENT 'Telefono',
  attivo TINYINT(1) NOT NULL DEFAULT 1 COMMENT 'Attivo',
  prossima_richiesta DATE NULL COMMENT 'Solo per i locali medici: alla data AURA manda l''e-mail con le planimetrie da sottoscrivere. Vuota: nessun invio',
  ogni_mesi SMALLINT NULL DEFAULT 12 COMMENT 'Dopo l''invio la data avanza da sola; vuoto: una volta sola',
  ultima_richiesta DATE NULL COMMENT 'Ultima richiesta',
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
  KEY ix_mt_referenti_sede_id (sede_id),
  CONSTRAINT fk_mt_referenti_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_referenti_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_referenti_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_referenti_prossima_richiesta (prossima_richiesta)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Referenti [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_sottoscrizioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  referente_id BIGINT UNSIGNED NOT NULL COMMENT 'Referente',
  programmata_il DATE NOT NULL COMMENT 'Per mandarla subito: oggi',
  stato VARCHAR(20) NOT NULL DEFAULT 'da inviare' COMMENT 'Stato',
  inviata_il DATETIME NULL COMMENT 'Inviata il',
  destinatario VARCHAR(150) NULL COMMENT 'Inviata a',
  n_planimetrie SMALLINT NULL COMMENT 'Planimetrie',
  solleciti SMALLINT NOT NULL DEFAULT 0 COMMENT 'Solleciti',
  sollecito_il DATE NULL COMMENT 'Ogni 15 giorni, al più 2',
  sottoscritta_il DATE NULL COMMENT 'Sottoscritta il',
  protocollo VARCHAR(100) NULL COMMENT 'Del documento firmato: va scritto con la data',
  confermati SMALLINT NULL COMMENT 'Planimetrie sottoscritte',
  errore VARCHAR(255) NULL COMMENT 'Motivo',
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
  KEY ix_mt_sottoscrizioni_sede_id (sede_id),
  CONSTRAINT fk_mt_sottoscrizioni_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_sottoscrizioni_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_sottoscrizioni_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_sottoscrizioni_referente_id (referente_id),
  CONSTRAINT fk_mt_sottoscrizioni_referente_id FOREIGN KEY (referente_id) REFERENCES mt_referenti (id),
  KEY ix_mt_sottoscrizioni_stato (stato)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Richieste di sottoscrizione [AURA manutenzione]';

-- Verifica
SELECT 'mt_legionella_eventi' AS tabella, COUNT(*) AS righe FROM mt_legionella_eventi
UNION ALL SELECT 'mt_legionella_azioni' AS tabella, COUNT(*) AS righe FROM mt_legionella_azioni
UNION ALL SELECT 'mt_referenti' AS tabella, COUNT(*) AS righe FROM mt_referenti
UNION ALL SELECT 'mt_sottoscrizioni' AS tabella, COUNT(*) AS righe FROM mt_sottoscrizioni;
