-- AURA – Manutenzione (23/12/2026, migrazione 0164): locali medici, acqua e legionella
-- (common/manutenzione/locali_medici.py e acqua.py). Tabelle nuove, si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS mt_locali_medici (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  tipo VARCHAR(30) NOT NULL DEFAULT 'planimetria' COMMENT 'Planimetria con i gruppi dei locali, o verbale delle verifiche',
  data DATE NOT NULL COMMENT 'Della revisione o della verifica',
  reparto VARCHAR(100) NULL COMMENT 'Se non riguarda tutta la sede o il padiglione',
  riferimento VARCHAR(100) NULL COMMENT 'Tavola, revisione o numero',
  ditta VARCHAR(150) NULL COMMENT 'Ditta o professionista',
  superato TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Sì se c''è una versione più recente: resta come storico',
  sottoscritto_da VARCHAR(100) NULL COMMENT 'Planimetrie: il responsabile sanitario. Si compila da Referenti',
  sottoscritto_il DATE NULL COMMENT 'Sottoscritto il',
  protocollo VARCHAR(100) NULL COMMENT 'Protocollo della firma',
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
  KEY ix_mt_locali_medici_sede_id (sede_id),
  CONSTRAINT fk_mt_locali_medici_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_locali_medici_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_locali_medici_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Documenti dei locali medici [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_acqua_impianti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Facoltativo: il padiglione dove si trova',
  codice_impianto VARCHAR(30) NULL COMMENT 'Codice dell''impianto nel gestionale tecnico dell''ente (non si censisce due volte)',
  descrizione VARCHAR(255) NULL COMMENT 'Descrizione',
  ubicazione VARCHAR(150) NULL COMMENT 'Piano, locale tecnico',
  stato VARCHAR(20) NOT NULL DEFAULT 'in esercizio' COMMENT 'Stato',
  tipo VARCHAR(40) NOT NULL DEFAULT 'rete idrico-sanitaria' COMMENT 'Tipo',
  classe VARCHAR(10) NULL COMMENT 'Allegato VIII D.Lgs. 18/2023. A: strutture con ricovero; B: senza ricovero; C: ricettive, ristorazione, mense; D: caserme, sport, piscine; nessuna: edificio non prioritario',
  rischio_molto_elevato TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Trapianti, oncologie, ematologie, terapia intensiva neonatale, vasche per il parto (D.G.R. 828/2017): l''acqua deve essere priva di Legionella',
  gidi VARCHAR(100) NULL COMMENT 'Gestore idrico della distribuzione interna (D.Lgs. 18/2023)',
  responsabile VARCHAR(100) NULL COMMENT 'Team leader o responsabile',
  valutazione_mesi SMALLINT NULL COMMENT 'Proposta: 12, la valutazione si rivede almeno ogni anno',
  campionamento_mesi SMALLINT NULL COMMENT 'Proposta: 6; 3 con pazienti a rischio molto elevato e per i riuniti; 2 per le torri evaporative',
  tll_mesi SMALLINT NULL COMMENT 'Più stretta di quella ordinaria, decisa dal team locale legionella; vuoto se non c''è',
  tll_dal DATE NULL COMMENT 'Decisa il',
  tll_fino_al DATE NULL COMMENT 'Poi si torna alla frequenza ordinaria; vuoto: fino a nuova decisione',
  tll_motivo VARCHAR(255) NULL COMMENT 'Es. evento n. 5 del registro, verbale del TLL',
  ultima_valutazione DATE NULL COMMENT 'Ultima valutazione',
  prossima_valutazione DATE NULL COMMENT 'Prossima revisione',
  prossima_distribuzione DATE NULL COMMENT 'Prima entro il 12/1/2029, poi almeno ogni 6 anni (art. 6 c. 8)',
  ultimo_campionamento DATE NULL COMMENT 'Ultimo campionamento periodico',
  prossimo_campionamento DATE NULL COMMENT 'Prossimo campionamento',
  misure_aperte INTEGER NOT NULL DEFAULT 0 COMMENT 'Misure aperte',
  prossima_scadenza DATE NULL COMMENT 'Prossima scadenza',
  prossimo_adempimento VARCHAR(120) NULL COMMENT 'Che cosa scade',
  da_completare VARCHAR(255) NULL COMMENT 'Da completare',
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
  KEY ix_mt_acqua_impianti_sede_id (sede_id),
  CONSTRAINT fk_mt_acqua_impianti_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_mt_acqua_impianti_padiglione_id (padiglione_id),
  CONSTRAINT fk_mt_acqua_impianti_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  KEY ix_mt_acqua_impianti_prossima_scadenza (prossima_scadenza)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Impianti idrici [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_acqua_valutazioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  impianto_id BIGINT UNSIGNED NOT NULL COMMENT 'Impianto idrico',
  tipo VARCHAR(50) NOT NULL DEFAULT 'rischio legionella' COMMENT 'Valutazione',
  data DATE NOT NULL COMMENT 'Data',
  redatta_da VARCHAR(100) NULL COMMENT 'Redatta da',
  livello VARCHAR(50) NULL COMMENT 'Come scritto nel documento',
  documento VARCHAR(100) NULL COMMENT 'Documento o protocollo',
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
  KEY ix_mt_acqua_valutazioni_impianto_id (impianto_id),
  CONSTRAINT fk_mt_acqua_valutazioni_impianto_id FOREIGN KEY (impianto_id) REFERENCES mt_acqua_impianti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Valutazioni del rischio [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_acqua_campagne (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  impianto_id BIGINT UNSIGNED NOT NULL COMMENT 'Impianto idrico',
  data DATE NOT NULL COMMENT 'Data del prelievo',
  motivo VARCHAR(40) NOT NULL DEFAULT 'periodica' COMMENT 'Solo la campagna periodica sposta il prossimo campionamento',
  casi TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Casi associati alla struttura: si applicano le Tabelle 5 e 6 al posto della 13 e della 9',
  laboratorio VARCHAR(100) NULL COMMENT 'Laboratorio',
  rapporto VARCHAR(100) NULL COMMENT 'Rapporto di prova',
  n_campioni INTEGER NOT NULL DEFAULT 0 COMMENT 'Con il risultato',
  n_positivi INTEGER NOT NULL DEFAULT 0 COMMENT 'Oltre 100 UFC/L',
  massimo INTEGER NULL COMMENT 'Massimo (UFC/L)',
  indicazione TEXT NULL COMMENT 'Riferimento: D.G.R. Emilia-Romagna 828/2017. Decidono il responsabile della struttura e il team locale legionella (TLL), non AURA.',
  decisione TEXT NULL COMMENT 'Che cosa hanno deciso il responsabile della struttura e il team locale legionella',
  deciso_il DATE NULL COMMENT 'Deciso il',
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
  KEY ix_mt_acqua_campagne_impianto_id (impianto_id),
  CONSTRAINT fk_mt_acqua_campagne_impianto_id FOREIGN KEY (impianto_id) REFERENCES mt_acqua_impianti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Campagne di campionamento [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_acqua_campioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  campagna_id BIGINT UNSIGNED NOT NULL COMMENT 'Campagna',
  punto VARCHAR(150) NOT NULL COMMENT 'Punto di prelievo',
  acqua VARCHAR(10) NOT NULL DEFAULT 'calda' COMMENT 'Acqua',
  rischio_molto_elevato TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Fuori dalla tabella: qui la Legionella non deve essere rilevabile',
  punto_tipo VARCHAR(30) NULL COMMENT 'Che cosa misura',
  filtro VARCHAR(15) NULL COMMENT 'Vuoto se il punto non ha filtri',
  temperatura NUMERIC(4, 1) NULL COMMENT 'Temperatura (°C)',
  ufc_l INTEGER NULL COMMENT '0 se non rilevata; vuoto finché manca il risultato',
  limite INTEGER NULL COMMENT 'Con «<50» nel rapporto: Legionella 0 e limite 50',
  biocida_mg_l NUMERIC(6, 2) NULL COMMENT 'Cloro, biossido o monoclorammina al prelievo',
  specie VARCHAR(80) NULL COMMENT 'Specie e sierogruppo',
  rapporto VARCHAR(60) NULL COMMENT 'Rapporto di prova',
  fascia VARCHAR(20) NULL COMMENT 'Fascia (UFC/L)',
  file VARCHAR(700) NULL COMMENT 'Il PDF da cui AURA ha importato il campione',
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
  KEY ix_mt_acqua_campioni_campagna_id (campagna_id),
  KEY ix_mt_acqua_campioni_file (file(190)),
  CONSTRAINT fk_mt_acqua_campioni_campagna_id FOREIGN KEY (campagna_id) REFERENCES mt_acqua_campagne (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Campioni [AURA manutenzione]';

CREATE TABLE IF NOT EXISTS mt_acqua_misure (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  impianto_id BIGINT UNSIGNED NOT NULL COMMENT 'Impianto idrico',
  campagna_id BIGINT UNSIGNED NULL COMMENT 'Facoltativa: il campionamento che l''ha richiesta',
  misura VARCHAR(255) NOT NULL COMMENT 'Misura correttiva',
  responsabile VARCHAR(100) NULL COMMENT 'Responsabile',
  termine DATE NULL COMMENT 'Entro',
  chiusa_il DATE NULL COMMENT 'Chiusa il',
  esito VARCHAR(255) NULL COMMENT 'Esito',
  stato VARCHAR(10) NULL COMMENT 'Stato',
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
  KEY ix_mt_acqua_misure_impianto_id (impianto_id),
  CONSTRAINT fk_mt_acqua_misure_impianto_id FOREIGN KEY (impianto_id) REFERENCES mt_acqua_impianti (id),
  KEY ix_mt_acqua_misure_campagna_id (campagna_id),
  CONSTRAINT fk_mt_acqua_misure_campagna_id FOREIGN KEY (campagna_id) REFERENCES mt_acqua_campagne (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Misure correttive [AURA manutenzione]';

-- Verifica
SELECT 'mt_locali_medici' AS tabella, COUNT(*) AS righe FROM mt_locali_medici
UNION ALL SELECT 'mt_acqua_impianti' AS tabella, COUNT(*) AS righe FROM mt_acqua_impianti
UNION ALL SELECT 'mt_acqua_valutazioni' AS tabella, COUNT(*) AS righe FROM mt_acqua_valutazioni
UNION ALL SELECT 'mt_acqua_campagne' AS tabella, COUNT(*) AS righe FROM mt_acqua_campagne
UNION ALL SELECT 'mt_acqua_campioni' AS tabella, COUNT(*) AS righe FROM mt_acqua_campioni
UNION ALL SELECT 'mt_acqua_misure' AS tabella, COUNT(*) AS righe FROM mt_acqua_misure;
