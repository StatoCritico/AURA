-- AURA – Affitti (23/12/2026, migrazione 0200): locazioni attive e passive con le rate, condomini e spese, stime e costi
-- degli immobili da reddito, aste e offerte, indici FOI e tassi legali.
--
-- Modelli: common/affitti/modelli.py. Rieseguibile: crea solo ciò che manca, nessun dato esistente cambia. Indici e tassi
-- iniziali solo nelle tabelle vuote (fonti in progettazione/aura_affitti.md). Le migrazioni 0201-0209 sono riservate ad Affitti.
--
-- 24/12/2026: impostazioni di Affitti (intestazione dei documenti, stato dell'indice FOI automatico), voce «ISTAT» di Archivi → Server
-- MCP (servizio mcp-istat; un indirizzo scritto a mano resta) e gruppo «Patrimonio», creato una volta sola: se lo si elimina non torna.
-- I permessi del gruppo li scrive l'API al primo accesso (common/gruppi.py): «Usa» su Affitti, Patrimonio e Atti.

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

CREATE TABLE IF NOT EXISTS affitti_attive (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  riferimento VARCHAR(60) NULL COMMENT 'Numero o codice del contratto usato dall''ufficio',
  sede_id BIGINT UNSIGNED NOT NULL,
  porzione VARCHAR(255) NULL COMMENT 'Piano, unità, locale; vuoto se tutta la sede',
  dati_catastali VARCHAR(255) NULL,
  tipo VARCHAR(20) NOT NULL DEFAULT 'Uso diverso',
  stato VARCHAR(30) NOT NULL DEFAULT 'In corso',
  controparte VARCHAR(255) NOT NULL COMMENT 'Conduttore nelle attive, locatore nelle passive',
  controparte_cf VARCHAR(16) NULL,
  contatti VARCHAR(255) NULL,
  uso VARCHAR(255) NULL,
  superficie_mq DECIMAL(10,2) NULL,
  data_stipula DATE NULL,
  data_decorrenza DATE NOT NULL,
  data_scadenza DATE NULL COMMENT 'Fine del periodo in corso',
  rinnovo VARCHAR(10) NULL,
  rinnovo_anni SMALLINT NULL,
  preavviso_mesi SMALLINT NULL COMMENT 'Vuoto: 12 per uso diverso e fondi rustici, 6 per abitativa',
  data_disdetta DATE NULL,
  canone_annuo DECIMAL(14,2) NULL COMMENT 'Quello in vigore, senza IVA',
  canone_iniziale DECIMAL(14,2) NULL,
  periodicita VARCHAR(16) NOT NULL DEFAULT 'Mensile',
  giorno_scadenza SMALLINT NULL COMMENT 'Vuoto: 5. Rate anticipate, nel primo mese del periodo',
  aliquota_iva DECIMAL(6,3) NULL COMMENT 'Vuoto se esente o fuori campo',
  istat_percentuale DECIMAL(6,3) NULL COMMENT 'Quota della variazione FOI scritta nel contratto; vuoto se non previsto',
  istat_mese SMALLINT NULL COMMENT 'Vuoto: due mesi prima della ricorrenza, l''ultimo di solito già pubblicato',
  ultimo_aggiornamento DATE NULL,
  registrazione VARCHAR(120) NULL,
  data_registrazione DATE NULL,
  registro_modo VARCHAR(12) NULL,
  deposito DECIMAL(14,2) NULL,
  deposito_forma VARCHAR(16) NULL,
  deposito_scadenza DATE NULL,
  canone_congruo DECIMAL(14,2) NULL COMMENT 'Dal parere di congruità o dalla stima',
  congruita VARCHAR(255) NULL COMMENT 'Chi lo ha dato, numero e data',
  atto VARCHAR(255) NULL COMMENT 'Delibera o determina',
  documento VARCHAR(400) NULL COMMENT 'Percorso del file o della cartella',
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_attive_sede_id (sede_id),
  CONSTRAINT fk_affitti_attive_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Locazioni attive: l''ente dà in locazione. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_incassi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contratto_id BIGINT UNSIGNED NOT NULL,
  voce VARCHAR(24) NOT NULL DEFAULT 'Canone',
  periodo_dal DATE NULL,
  periodo_al DATE NULL,
  scadenza DATE NOT NULL,
  importo DECIMAL(14,2) NOT NULL COMMENT 'IVA compresa, se dovuta',
  pagato DECIMAL(14,2) NULL,
  data_pagamento DATE NULL,
  estremi VARCHAR(120) NULL COMMENT 'Fattura, reversale o mandato',
  sollecito DATE NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_incassi_contratto_id (contratto_id),
  CONSTRAINT fk_affitti_incassi_contratto_id FOREIGN KEY (contratto_id) REFERENCES affitti_attive (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Rate delle locazioni attive. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_passive (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  riferimento VARCHAR(60) NULL COMMENT 'Numero o codice del contratto usato dall''ufficio',
  sede_id BIGINT UNSIGNED NOT NULL,
  porzione VARCHAR(255) NULL COMMENT 'Piano, unità, locale; vuoto se tutta la sede',
  dati_catastali VARCHAR(255) NULL,
  tipo VARCHAR(20) NOT NULL DEFAULT 'Uso diverso',
  stato VARCHAR(30) NOT NULL DEFAULT 'In corso',
  controparte VARCHAR(255) NOT NULL COMMENT 'Conduttore nelle attive, locatore nelle passive',
  controparte_cf VARCHAR(16) NULL,
  contatti VARCHAR(255) NULL,
  uso VARCHAR(255) NULL,
  superficie_mq DECIMAL(10,2) NULL,
  data_stipula DATE NULL,
  data_decorrenza DATE NOT NULL,
  data_scadenza DATE NULL COMMENT 'Fine del periodo in corso',
  rinnovo VARCHAR(10) NULL,
  rinnovo_anni SMALLINT NULL,
  preavviso_mesi SMALLINT NULL COMMENT 'Vuoto: 12 per uso diverso e fondi rustici, 6 per abitativa',
  data_disdetta DATE NULL,
  canone_annuo DECIMAL(14,2) NULL COMMENT 'Quello in vigore, senza IVA',
  canone_iniziale DECIMAL(14,2) NULL,
  periodicita VARCHAR(16) NOT NULL DEFAULT 'Mensile',
  giorno_scadenza SMALLINT NULL COMMENT 'Vuoto: 5. Rate anticipate, nel primo mese del periodo',
  aliquota_iva DECIMAL(6,3) NULL COMMENT 'Vuoto se esente o fuori campo',
  istat_percentuale DECIMAL(6,3) NULL COMMENT 'Quota della variazione FOI scritta nel contratto; vuoto se non previsto',
  istat_mese SMALLINT NULL COMMENT 'Vuoto: due mesi prima della ricorrenza, l''ultimo di solito già pubblicato',
  ultimo_aggiornamento DATE NULL,
  registrazione VARCHAR(120) NULL,
  data_registrazione DATE NULL,
  registro_modo VARCHAR(12) NULL,
  deposito DECIMAL(14,2) NULL,
  deposito_forma VARCHAR(16) NULL,
  deposito_scadenza DATE NULL,
  canone_congruo DECIMAL(14,2) NULL COMMENT 'Dal parere di congruità o dalla stima',
  congruita VARCHAR(255) NULL COMMENT 'Chi lo ha dato, numero e data',
  atto VARCHAR(255) NULL COMMENT 'Delibera o determina',
  documento VARCHAR(400) NULL COMMENT 'Percorso del file o della cartella',
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_passive_sede_id (sede_id),
  CONSTRAINT fk_affitti_passive_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Locazioni passive: l''ente prende in locazione. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_pagamenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contratto_id BIGINT UNSIGNED NOT NULL,
  voce VARCHAR(24) NOT NULL DEFAULT 'Canone',
  periodo_dal DATE NULL,
  periodo_al DATE NULL,
  scadenza DATE NOT NULL,
  importo DECIMAL(14,2) NOT NULL COMMENT 'IVA compresa, se dovuta',
  pagato DECIMAL(14,2) NULL,
  data_pagamento DATE NULL,
  estremi VARCHAR(120) NULL COMMENT 'Fattura, reversale o mandato',
  sollecito DATE NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_pagamenti_contratto_id (contratto_id),
  CONSTRAINT fk_affitti_pagamenti_contratto_id FOREIGN KEY (contratto_id) REFERENCES affitti_passive (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Rate delle locazioni passive. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_condomini (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  denominazione VARCHAR(255) NOT NULL,
  sede_id BIGINT UNSIGNED NULL,
  titolo VARCHAR(16) NULL,
  amministratore VARCHAR(255) NULL,
  contatti VARCHAR(255) NULL,
  codice_fiscale VARCHAR(16) NULL,
  millesimi DECIMAL(8,3) NULL,
  chiusura_esercizio VARCHAR(5) NULL COMMENT 'giorno/mese, es. 31/12',
  documento VARCHAR(400) NULL COMMENT 'Percorso di regolamento, tabelle e verbali',
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_condomini_sede_id (sede_id),
  CONSTRAINT fk_affitti_condomini_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Condomini con unità dell''ente. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_spese (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  condominio_id BIGINT UNSIGNED NOT NULL,
  esercizio SMALLINT NOT NULL,
  fase VARCHAR(12) NOT NULL DEFAULT 'Preventivo',
  natura VARCHAR(14) NOT NULL DEFAULT 'Ordinaria',
  descrizione VARCHAR(255) NULL,
  delibera DATE NULL,
  scadenza DATE NULL,
  importo DECIMAL(14,2) NOT NULL COMMENT 'Negativa se è un conguaglio a credito',
  pagato DECIMAL(14,2) NULL,
  data_pagamento DATE NULL,
  estremi VARCHAR(120) NULL,
  locazione_id BIGINT UNSIGNED NULL COMMENT 'Conduttore a cui chiedere il rimborso',
  quota_conduttore DECIMAL(6,3) NULL,
  richiesta DATE NULL,
  rimborsato DECIMAL(14,2) NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_spese_condominio_id (condominio_id),
  KEY ix_affitti_spese_locazione_id (locazione_id),
  CONSTRAINT fk_affitti_spese_condominio_id FOREIGN KEY (condominio_id) REFERENCES affitti_condomini (id),
  CONSTRAINT fk_affitti_spese_locazione_id FOREIGN KEY (locazione_id) REFERENCES affitti_attive (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Spese condominiali e rimborsi dei conduttori. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_stime (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL,
  porzione VARCHAR(255) NULL COMMENT 'Vuoto se tutta la sede',
  data DATE NOT NULL,
  metodo VARCHAR(20) NOT NULL DEFAULT 'Perizia interna',
  valore DECIMAL(14,2) NULL,
  canone DECIMAL(14,2) NULL,
  autore VARCHAR(255) NULL,
  documento VARCHAR(400) NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_stime_sede_id (sede_id),
  CONSTRAINT fk_affitti_stime_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Stime degli immobili da reddito. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_costi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL,
  anno SMALLINT NOT NULL,
  voce VARCHAR(24) NOT NULL COMMENT 'Le spese condominiali si sommano da sole',
  importo DECIMAL(14,2) NOT NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_costi_sede_id (sede_id),
  CONSTRAINT fk_affitti_costi_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Costi annui degli immobili da reddito. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_aste (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  oggetto VARCHAR(255) NOT NULL,
  sede_id BIGINT UNSIGNED NULL,
  lotto VARCHAR(60) NULL,
  scopo VARCHAR(12) NOT NULL DEFAULT 'Vendita',
  procedura VARCHAR(30) NOT NULL DEFAULT 'Asta pubblica',
  esperimento SMALLINT NOT NULL DEFAULT 1,
  stato VARCHAR(16) NOT NULL DEFAULT 'In preparazione',
  base DECIMAL(14,2) NULL COMMENT 'Prezzo, o canone annuo se per locazione',
  cauzione DECIMAL(14,2) NULL,
  delibera VARCHAR(255) NULL,
  autorizzazione VARCHAR(16) NOT NULL DEFAULT 'Da verificare' COMMENT 'D.Lgs. 502/1992, art. 5: vendite',
  interesse_culturale VARCHAR(20) NOT NULL DEFAULT 'Da verificare' COMMENT 'D.Lgs. 42/2004: verifica per gli immobili con più di 70 anni',
  prelazione VARCHAR(16) NOT NULL DEFAULT 'Da verificare',
  prelazione_scadenza DATE NULL,
  conformita TINYINT(1) NULL,
  ape TINYINT(1) NULL COMMENT 'Sì anche se non dovuto',
  cdu TINYINT(1) NULL COMMENT 'Terreni; sì anche se non dovuto',
  libero TINYINT(1) NULL,
  pubblicazione DATE NULL,
  termine_offerte DATE NULL,
  seduta DATE NULL,
  aggiudicatario VARCHAR(255) NULL,
  aggiudicazione DECIMAL(14,2) NULL,
  stipula_entro DATE NULL,
  data_stipula DATE NULL,
  documento VARCHAR(400) NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_aste_sede_id (sede_id),
  CONSTRAINT fk_affitti_aste_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Aste e altre procedure di vendita o locazione. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_offerte (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  asta_id BIGINT UNSIGNED NOT NULL,
  offerente VARCHAR(255) NOT NULL,
  protocollo VARCHAR(60) NULL,
  importo DECIMAL(14,2) NULL,
  cauzione TINYINT(1) NULL,
  ammessa TINYINT(1) NULL,
  motivo TEXT NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_offerte_asta_id (asta_id),
  CONSTRAINT fk_affitti_offerte_asta_id FOREIGN KEY (asta_id) REFERENCES affitti_aste (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Offerte delle aste. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_indici (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  anno SMALLINT NOT NULL,
  mese SMALLINT NOT NULL,
  variazione DECIMAL(6,3) NOT NULL COMMENT 'Sullo stesso mese dell''anno prima, senza tabacchi',
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Variazione annua FOI senza tabacchi. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_tassi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  anno SMALLINT NOT NULL,
  tasso DECIMAL(6,3) NOT NULL,
  norma VARCHAR(120) NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Tasso degli interessi legali. [AURA 0200]';

CREATE TABLE IF NOT EXISTS affitti_aggiornamenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  verso VARCHAR(8) NOT NULL,
  contratto_id BIGINT UNSIGNED NOT NULL,
  data DATE NOT NULL,
  indice VARCHAR(7) NOT NULL,
  variazione DECIMAL(6,3) NOT NULL,
  percentuale DECIMAL(6,3) NOT NULL,
  canone_prima DECIMAL(14,2) NOT NULL,
  canone_dopo DECIMAL(14,2) NOT NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_affitti_aggiornamenti_contratto (verso, contratto_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Storico degli aggiornamenti ISTAT dei canoni. [AURA 0200]';

INSERT INTO affitti_indici (anno, mese, variazione, origine)
SELECT s.*, 'aura' FROM (
  SELECT 2025 AS anno, 1 AS mese, 1.3 AS variazione
  UNION ALL SELECT 2025 AS anno, 2 AS mese, 1.5 AS variazione
  UNION ALL SELECT 2025 AS anno, 3 AS mese, 1.7 AS variazione
  UNION ALL SELECT 2025 AS anno, 4 AS mese, 1.7 AS variazione
  UNION ALL SELECT 2025 AS anno, 5 AS mese, 1.4 AS variazione
  UNION ALL SELECT 2025 AS anno, 6 AS mese, 1.5 AS variazione
  UNION ALL SELECT 2025 AS anno, 7 AS mese, 1.5 AS variazione
  UNION ALL SELECT 2025 AS anno, 8 AS mese, 1.4 AS variazione
  UNION ALL SELECT 2025 AS anno, 9 AS mese, 1.4 AS variazione
  UNION ALL SELECT 2025 AS anno, 10 AS mese, 1.1 AS variazione
  UNION ALL SELECT 2025 AS anno, 11 AS mese, 1.0 AS variazione
  UNION ALL SELECT 2025 AS anno, 12 AS mese, 1.1 AS variazione
  UNION ALL SELECT 2026 AS anno, 1 AS mese, 0.8 AS variazione
  UNION ALL SELECT 2026 AS anno, 2 AS mese, 1.1 AS variazione
  UNION ALL SELECT 2026 AS anno, 3 AS mese, 1.5 AS variazione
  UNION ALL SELECT 2026 AS anno, 4 AS mese, 2.6 AS variazione
  UNION ALL SELECT 2026 AS anno, 5 AS mese, 3.0 AS variazione
  UNION ALL SELECT 2026 AS anno, 6 AS mese, 2.9 AS variazione
  UNION ALL SELECT 2026 AS anno, 7 AS mese, 2.8 AS variazione
  UNION ALL SELECT 2026 AS anno, 8 AS mese, 3.4 AS variazione
  UNION ALL SELECT 2026 AS anno, 9 AS mese, 4.0 AS variazione
  UNION ALL SELECT 2026 AS anno, 10 AS mese, 5.4 AS variazione
  UNION ALL SELECT 2026 AS anno, 11 AS mese, 5.2 AS variazione
) AS s WHERE NOT EXISTS (SELECT 1 FROM affitti_indici);

INSERT INTO affitti_tassi (anno, tasso, norma, origine)
SELECT s.*, 'aura' FROM (
  SELECT 2022 AS anno, 1.25 AS tasso, NULL AS norma
  UNION ALL SELECT 2023 AS anno, 5.0 AS tasso, NULL AS norma
  UNION ALL SELECT 2024 AS anno, 2.5 AS tasso, NULL AS norma
  UNION ALL SELECT 2025 AS anno, 2.0 AS tasso, NULL AS norma
  UNION ALL SELECT 2026 AS anno, 1.6 AS tasso, 'D.M. 10/12/2025' AS norma
  UNION ALL SELECT 2027 AS anno, 3.4 AS tasso, 'D.M. 14/12/2026' AS norma
) AS s WHERE NOT EXISTS (SELECT 1 FROM affitti_tassi);

-- Voce del server MCP dell'ISTAT
INSERT IGNORE INTO server_mcp (id, codice, nome, attivo, predefinito, esterno) VALUES (UUID(), 'istat', 'ISTAT', TRUE, TRUE, FALSE);
UPDATE server_mcp SET
    descrizione = 'Statistiche ufficiali dell''ISTAT (API SDMX di esploradati.istat.it): ricerca dei flussi di dati, dimensioni, dati. AURA lo usa per aggiornare da sola l''indice FOI dei canoni (Affitti → Indici).',
    url = 'http://mcp-istat:8000/mcp/', intestazione = 'Authorization',
    sorgente = 'https://github.com/ondata/istat_mcp_server', licenza = 'MIT',
    note = 'Server di Vincenzo Patruno e Andrea Borruso (onData). Contenitore aura-mcp-istat (docker compose --profile mcp up -d mcp-istat), nessuna porta sull''host; esce verso esploradati.istat.it. Dati ISTAT, CC BY 4.0. L''indirizzo finisce con la barra.'
WHERE codice = 'istat' AND (url IS NULL OR url = '');

-- Impostazioni e gruppo Patrimonio. Set di caratteri e collazione del database, per le chiavi esterne su enti e strutture
CREATE TABLE IF NOT EXISTS affitti_impostazioni (
  ente_id CHAR(36) NOT NULL,
  struttura_id CHAR(36) NULL COMMENT 'Struttura che intesta i documenti. Vuoto: quella amministrativa del patrimonio',
  foi_richiesto DATETIME NULL,
  foi_ultimo DATETIME NULL,
  foi_esito VARCHAR(12) NULL,
  foi_messaggio TEXT NULL,
  PRIMARY KEY (ente_id),
  CONSTRAINT fk_affitti_impostazioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE,
  CONSTRAINT fk_affitti_impostazioni_struttura FOREIGN KEY (struttura_id) REFERENCES strutture (id) ON DELETE SET NULL
) ENGINE=InnoDB COMMENT='Impostazioni di Affitti. [AURA 0200]';

UPDATE gruppi v JOIN enti e ON e.id = v.ente_id SET v.ordine = v.ordine + 1
WHERE v.codice = 'VISITATORI' AND NOT EXISTS (SELECT 1 FROM affitti_impostazioni i WHERE i.ente_id = e.id);
INSERT INTO gruppi (id, ente_id, codice, nome, ordine, ruoli, predefinito)
SELECT UUID(), v.ente_id, 'PATRIMONIO', 'Patrimonio', v.ordine - 1, JSON_ARRAY('REDATTORE'), TRUE
FROM gruppi v
WHERE v.codice = 'VISITATORI' AND NOT EXISTS (SELECT 1 FROM affitti_impostazioni i WHERE i.ente_id = v.ente_id)
  AND NOT EXISTS (SELECT 1 FROM (SELECT ente_id FROM gruppi WHERE codice = 'PATRIMONIO' OR nome = 'Patrimonio') g WHERE g.ente_id = v.ente_id);
INSERT IGNORE INTO affitti_impostazioni (ente_id) SELECT id FROM enti;

-- Verifica: 14 tabelle, 23 indici, 6 tassi, server MCP 1, gruppo Patrimonio 1 per ente
SELECT (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_COMMENT LIKE '%[AURA 0200]') AS tabelle,
       (SELECT COUNT(*) FROM affitti_indici) AS indici, (SELECT COUNT(*) FROM affitti_tassi) AS tassi,
       (SELECT COUNT(*) FROM server_mcp WHERE codice = 'istat') AS server_istat,
       (SELECT COUNT(*) FROM gruppi WHERE nome = 'Patrimonio') AS gruppo_patrimonio;
