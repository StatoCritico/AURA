-- AURA - Tabelle dei dati dell'ufficio tecnico per le installazioni nuove (19/12/2026).
--
-- Patrimonio (ambiti, comuni, sedi, catasto, padiglioni, asset), contratti (tipi_contratto, operatori, rup,
-- codici_appalti, classificazioni, contratti, contratti_storico, interventi, ruoli, tipi_ruolo) e le tabelle
-- del vecchio servizio di documenti lette dai modelli (tipi_documento, modelli, richieste_documenti, cartelle,
-- documenti). Fino al 18/12/2026 le creava lo «schema del piano» nel database di NocoBase e nessuna
-- migrazione di AURA le conteneva: un'installazione nuova partiva senza e Patrimonio e Contratti non
-- funzionavano. Dal 18/12/2026 (decisione dell'utente) AURA è l'unica interfaccia del suo database e le sue
-- migrazioni possono creare queste tabelle.
--
-- Struttura: quella dell'archivio in produzione prima della 0107, cioè lo schema del piano alla v8
-- (01_struttura.sql con 06, 07, 08 e superficie_scoperta) più le colonne aggiunte dopo: sedi.da_reddito (v10),
-- contratti.classificazione_id (D98), contratti.codice_appalti_id e data_avvio_procedura (servizio di
-- documenti), e le tabelle create da NocoBase (rup, codici_appalti, tipi_ruolo). Le migrazioni successive
-- fanno il resto come in produzione: 0107 porta i contratti alla v9 (codice di 10 caratteri, AQNN e AQNNCANN,
-- esecutrice_id), 0109 sostituisce i trigger del codice (GSNN e gare AAGNN, tipo GS, bitrix_id facoltativo),
-- 0110 controlla gli indici unici del codice. Tabelle in utf8mb4_unicode_ci come nell'archivio (anche se la
-- collazione del database è un'altra); rup, codici_appalti e tipi_ruolo, nate da NocoBase, in utf8mb4_0900_ai_ci.
-- Il trigger dello storico dei contratti non legge più la tabella users di NocoBase (nel database di AURA
-- users è un'altra tabella): l'utente è modificato_da, scritto da AURA a ogni modifica.
--
-- Dati iniziali, solo nelle tabelle create da questo file e ancora vuote (MAI dati di un ente):
-- tipi di contratto AQ, CA, AD, BG (AQ e CA servono alla 0107, GS lo aggiunge la 0109); otto classificazioni
-- funzionali generiche; i codici degli appalti nazionali D163, D50, D50C, D36, D36C con la vigenza; gli undici
-- tipi di ruolo di riferimento (common/contratti/tipi_ruolo.py, RIFERIMENTO).
-- Ambiti, comuni, sedi, operatori, RUP e contratti si inseriscono da AURA (o con le importazioni).
--
-- Su un database che ha già le tabelle (installazione di produzione, archivio fuso il 29/11/2026) non cambia nulla: CREATE TABLE
-- IF NOT EXISTS, CREATE TRIGGER IF NOT EXISTS (MySQL 8.0.29 o successivo) e dati solo nelle tabelle nate qui.
-- Si può rilanciare. Si ferma sul vecchio database `nocobase`.
SET NAMES utf8mb4;

DROP PROCEDURE IF EXISTS aura_0029_controllo;
DELIMITER $$
CREATE PROCEDURE aura_0029_controllo()
BEGIN
  IF DATABASE() = 'nocobase' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Database di NocoBase: le migrazioni di AURA vanno eseguite sul database di AURA';
  END IF;
END$$
DELIMITER ;
CALL aura_0029_controllo();
DROP PROCEDURE aura_0029_controllo;

-- tabelle già presenti prima di questo file (23 nell'installazione di produzione, 0 in un'installazione nuova)
SELECT COUNT(*) INTO @aura_0029_prima FROM information_schema.TABLES
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('ambiti', 'comuni', 'sedi', 'catasto', 'padiglioni',
   'macro_categorie_asset', 'categorie_asset', 'asset', 'tipi_contratto', 'operatori', 'rup', 'codici_appalti',
   'classificazioni', 'contratti', 'contratti_storico', 'interventi', 'ruoli', 'tipi_ruolo', 'tipi_documento',
   'modelli', 'richieste_documenti', 'cartelle', 'documenti');

-- ---------------------------------------------------------------- ambiti
CREATE TABLE IF NOT EXISTS ambiti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  numero TINYINT NOT NULL COMMENT 'Da 1 a 6. E'' il primo carattere del codice sede',
  nome VARCHAR(100) NOT NULL COMMENT 'Nome dell''ambito territoriale',
  descrizione TEXT NULL,
  centro_costo VARCHAR(20) NULL COMMENT 'Centro di costo generale del territorio',
  bitrix_id INT NULL COMMENT 'Id dell''elemento specchio in Bitrix',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_ambiti_uuid (uuid),
  UNIQUE KEY uq_ambiti_numero (numero),
  KEY ix_ambiti_valido_al (valido_al),
  CONSTRAINT ck_ambiti_numero CHECK (numero BETWEEN 1 AND 6)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Ambiti territoriali dell''ente (da 1 a 6: primo carattere del codice sede). [AURA 0029]';

-- ---------------------------------------------------------------- comuni
CREATE TABLE IF NOT EXISTS comuni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice_istat CHAR(6) NOT NULL COMMENT 'Codice ISTAT, riferimento e non copia',
  denominazione VARCHAR(100) NOT NULL,
  provincia CHAR(2) NULL,
  ambito_id BIGINT UNSIGNED NOT NULL COMMENT 'Ambito di appartenenza: ogni comune e'' in uno solo',
  iri VARCHAR(255) NULL COMMENT 'IRI nell''ontologia (D25)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_comuni_uuid (uuid),
  UNIQUE KEY uq_comuni_codice_istat (codice_istat),
  KEY ix_comuni_ambito_id (ambito_id),
  CONSTRAINT fk_comuni_ambito_id FOREIGN KEY (ambito_id) REFERENCES ambiti (id),
  KEY ix_comuni_valido_al (valido_al)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Vocabolario dei comuni (codice ISTAT) con il loro ambito. [AURA 0029]';

-- ---------------------------------------------------------------- sedi
CREATE TABLE IF NOT EXISTS sedi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice VARCHAR(10) NOT NULL COMMENT 'NXXX. Il primo carattere e'' il numero dell''ambito',
  denominazione VARCHAR(200) NOT NULL,
  tipo VARCHAR(20) NOT NULL COMMENT 'edificio, terreno, raggruppamento',
  ambito_id BIGINT UNSIGNED NOT NULL COMMENT 'Coerente con il primo carattere del codice',
  comune_id BIGINT UNSIGNED NULL COMMENT 'Comune amministrativo (ISTAT)',
  destinazione VARCHAR(150) NULL COMMENT 'Destinazione d''uso a testo libero, come nell''elenco dei comprensori (es. Casa della Salute, Guardia medica estiva)',
  categoria VARCHAR(20) NULL COMMENT 'Categoria: ospedale, distretto, supporto, territorio (tutte le altre sedi), terreno (terreni), ambito (raggruppamenti nTTT degli ambiti territoriali)',
  possesso VARCHAR(20) NULL COMMENT 'indisponibile, proprieta, locazione, comodato, concessione',
  possesso_dettaglio VARCHAR(80) NULL COMMENT 'Dicitura originale del titolo di possesso (es. Comodato passivo, Locazione passiva)',
  data_affidamento DATE NULL COMMENT 'Data di affidamento quando e'' nota per esteso',
  anno_affidamento SMALLINT NULL COMMENT 'Anno di affidamento (anche quando manca il giorno)',
  indirizzo VARCHAR(200) NULL,
  localita VARCHAR(100) NULL COMMENT 'Citta o localita come scritta nell''elenco; il comune ISTAT e'' in comune_id',
  in_manutenzione TINYINT(1) NULL COMMENT 'Vero se la sede e'' in manutenzione; vuoto se da verificare',
  dismessa TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Vero se la sede e'' stata dismessa (dettagli nelle note)',
  da_reddito TINYINT(1) NULL COMMENT 'Immobile o terreno da reddito per l Azienda (locazione attiva, affitto): sottomenu Immobili da reddito di AURA (v10, 29/11/2026)',
  superficie_interna_mq DECIMAL(10,2) NULL COMMENT 'Metri quadri interni',
  superficie_pavimentata_mq DECIMAL(10,2) NULL COMMENT 'Metri quadri di aree pavimentate (grigi)',
  superficie_verde_mq DECIMAL(10,2) NULL COMMENT 'Metri quadri di aree verdi',
  superficie_scoperta_mq DECIMAL(10,2) NULL COMMENT 'Metri quadri di coperture calpestabili (ne interne ne esterne)',
  superficie_lorda_mq DECIMAL(10,2) NULL COMMENT 'NON USATA (28/10/2026): probabile doppione della interna, nascosta e da analizzare; copiata nella interna dove questa era vuota',
  censito_infocad TINYINT(1) NULL COMMENT 'Vero se la sede e'' censita nel gestionale tecnico dell''ente',
  planimetrie TINYINT(1) NULL COMMENT 'Vero se le planimetrie sono disponibili',
  latitudine DECIMAL(9,6) NULL,
  longitudine DECIMAL(9,6) NULL,
  centro_costo VARCHAR(20) NULL COMMENT 'Codice del centro di costo della sede',
  bitrix_id INT NULL COMMENT 'Id dell''elemento specchio in Bitrix',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_sedi_uuid (uuid),
  UNIQUE KEY uq_sedi_codice (codice),
  KEY ix_sedi_ambito_id (ambito_id),
  CONSTRAINT fk_sedi_ambito_id FOREIGN KEY (ambito_id) REFERENCES ambiti (id),
  KEY ix_sedi_comune_id (comune_id),
  CONSTRAINT fk_sedi_comune_id FOREIGN KEY (comune_id) REFERENCES comuni (id),
  KEY ix_sedi_valido_al (valido_al),
  KEY ix_sedi_ambito_tipo (ambito_id, tipo),
  CONSTRAINT ck_sedi_tipo CHECK (tipo IS NULL OR tipo IN ('edificio', 'terreno', 'raggruppamento')),
  CONSTRAINT ck_sedi_possesso CHECK (possesso IS NULL OR possesso IN ('indisponibile', 'proprieta', 'locazione', 'comodato', 'concessione')),
  CONSTRAINT ck_sedi_categoria CHECK (categoria IS NULL OR categoria IN ('ospedale', 'distretto', 'supporto', 'territorio', 'terreno', 'ambito')),
  CONSTRAINT ck_sedi_codice_formato CHECK (codice IS NULL OR REGEXP_LIKE(codice, '^[1-6][A-Z0-9]{3}$', 'c'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Sedi (comprensori): edifici, terreni e raggruppamenti territoriali, codice NXXX. Autorevole qui; specchio in Bitrix (Patrimonio). [AURA 0029]';

-- ---------------------------------------------------------------- catasto
CREATE TABLE IF NOT EXISTS catasto (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Una sede puo'' avere piu'' unita'' catastali',
  comune_catastale_id BIGINT UNSIGNED NULL COMMENT 'Puo'' differire dal comune amministrativo',
  foglio VARCHAR(10) NOT NULL,
  particella VARCHAR(10) NOT NULL,
  subalterno VARCHAR(10) NULL COMMENT 'Vuoto per i terreni',
  categoria VARCHAR(10) NULL COMMENT 'Categoria catastale, es. B/2, D/8',
  superficie_catastale_mq DECIMAL(10,2) NULL,
  principale TINYINT(1) NOT NULL COMMENT 'Marca l''unita'' che rappresenta la sede',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_catasto_uuid (uuid),
  KEY ix_catasto_sede_id (sede_id),
  CONSTRAINT fk_catasto_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_catasto_comune_catastale_id (comune_catastale_id),
  CONSTRAINT fk_catasto_comune_catastale_id FOREIGN KEY (comune_catastale_id) REFERENCES comuni (id),
  KEY ix_catasto_valido_al (valido_al)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Unita'' catastali di ciascuna sede. [AURA 0029]';

-- ---------------------------------------------------------------- padiglioni
CREATE TABLE IF NOT EXISTS padiglioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice VARCHAR(10) NOT NULL COMMENT 'NXXXZZZ: codice sede (4) + 3 caratteri. Coerente con la sede (trigger)',
  sede_id BIGINT UNSIGNED NOT NULL,
  nome VARCHAR(100) NULL COMMENT 'Es. Blocco 001, Edificio A, Ed. unico',
  descrizione VARCHAR(255) NULL,
  indirizzo VARCHAR(200) NULL,
  localita VARCHAR(100) NULL COMMENT 'Citta o localita come scritta nell''elenco',
  comune_id BIGINT UNSIGNED NULL COMMENT 'Comune amministrativo (ISTAT)',
  centro_costo VARCHAR(20) NULL COMMENT 'Codice del centro di costo del padiglione, se diverso da quello della sede',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_padiglioni_uuid (uuid),
  UNIQUE KEY uq_padiglioni_codice (codice),
  KEY ix_padiglioni_sede_id (sede_id),
  CONSTRAINT fk_padiglioni_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_padiglioni_comune_id (comune_id),
  CONSTRAINT fk_padiglioni_comune_id FOREIGN KEY (comune_id) REFERENCES comuni (id),
  KEY ix_padiglioni_valido_al (valido_al),
  CONSTRAINT ck_padiglioni_codice_formato CHECK (codice IS NULL OR REGEXP_LIKE(codice, '^[1-6][A-Z0-9]{6}$', 'c'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Padiglioni (edifici o blocchi) di ciascuna sede, codice NXXXZZZ = codice sede + 3 caratteri. [AURA 0029]';

-- ---------------------------------------------------------------- macro_categorie_asset
CREATE TABLE IF NOT EXISTS macro_categorie_asset (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  denominazione VARCHAR(100) NOT NULL COMMENT 'Es. IMPIANTO CLIMATIZZAZIONE',
  iri VARCHAR(255) NULL COMMENT 'IRI nell''ontologia (D25)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_macro_categorie_asset_uuid (uuid),
  UNIQUE KEY uq_macro_categorie_asset_denominazione (denominazione),
  KEY ix_macro_categorie_asset_valido_al (valido_al)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Vocabolario delle macro-categorie di asset. [AURA 0029]';

-- ---------------------------------------------------------------- categorie_asset
CREATE TABLE IF NOT EXISTS categorie_asset (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice CHAR(3) NOT NULL COMMENT 'Tre caratteri: compare nel codice dell''asset (YYY)',
  sigla VARCHAR(40) NOT NULL COMMENT 'Sigla del contratto, es. IMP_TVCC',
  denominazione VARCHAR(200) NOT NULL,
  macro_categoria_id BIGINT UNSIGNED NOT NULL,
  livello SMALLINT NULL COMMENT 'Livello CAT da 1 a 5: modo di gestione della manutenzione e della tracciatura nei registri',
  layer_cad VARCHAR(30) NULL COMMENT 'Layer del CAD (colonna LAYER del contratto)',
  subapp VARCHAR(60) NULL COMMENT 'Sotto-applicazione (colonna SUBAPP del contratto)',
  iri VARCHAR(255) NULL COMMENT 'IRI nell''ontologia (D25)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_categorie_asset_uuid (uuid),
  UNIQUE KEY uq_categorie_asset_codice (codice),
  UNIQUE KEY uq_categorie_asset_sigla (sigla),
  KEY ix_categorie_asset_macro_categoria_id (macro_categoria_id),
  CONSTRAINT fk_categorie_asset_macro_categoria_id FOREIGN KEY (macro_categoria_id) REFERENCES macro_categorie_asset (id),
  KEY ix_categorie_asset_valido_al (valido_al),
  CONSTRAINT ck_categorie_asset_codice_formato CHECK (codice IS NULL OR REGEXP_LIKE(codice, '^[A-Z0-9]{3}$', 'c'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Vocabolario delle categorie di asset (codice a 3 caratteri), ciascuna con la sua macro-categoria. [AURA 0029]';

-- ---------------------------------------------------------------- asset
CREATE TABLE IF NOT EXISTS asset (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice VARCHAR(12) NOT NULL COMMENT 'NXXX_YYY0000: codice sede, codice categoria (3), progressivo (4 cifre). Controllo di coerenza con sede e categoria',
  sede_id BIGINT UNSIGNED NOT NULL,
  categoria_asset_id BIGINT UNSIGNED NOT NULL COMMENT 'Da qui si risale alla macro-categoria',
  locale VARCHAR(20) NULL COMMENT 'NXXX[_ZZZ]_PKK_JJJ: corpo di fabbrica facoltativo, P/I + piano (decine, 5 = ammezzato), progressivo alfanumerico',
  descrizione VARCHAR(255) NULL,
  marca VARCHAR(100) NULL,
  modello VARCHAR(100) NULL,
  potenza DECIMAL(10,2) NULL COMMENT 'Una sola potenza per asset',
  potenza_udm VARCHAR(10) NULL COMMENT 'Unita'' di misura della potenza (kW, kVA, ...)',
  matricola VARCHAR(100) NULL,
  anno_installazione SMALLINT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_asset_uuid (uuid),
  UNIQUE KEY uq_asset_codice (codice),
  KEY ix_asset_sede_id (sede_id),
  CONSTRAINT fk_asset_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_asset_categoria_asset_id (categoria_asset_id),
  CONSTRAINT fk_asset_categoria_asset_id FOREIGN KEY (categoria_asset_id) REFERENCES categorie_asset (id),
  KEY ix_asset_valido_al (valido_al),
  CONSTRAINT ck_asset_codice_formato CHECK (codice IS NULL OR REGEXP_LIKE(codice, '^[1-6][A-Z0-9]{3}_[A-Z0-9]{3}[0-9]{4}$', 'c')),
  CONSTRAINT ck_asset_locale_formato CHECK (locale IS NULL OR REGEXP_LIKE(locale, '^[1-6][A-Z0-9]{3}(_[A-Z0-9]{3})?_[PI][0-9]{2}_[A-Z0-9]{3}$', 'c'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Asset da manutenere (impianti, apparecchiature, componenti). Codice NXXX_YYY0000. [AURA 0029]';

-- ---------------------------------------------------------------- tipi_contratto
CREATE TABLE IF NOT EXISTS tipi_contratto (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sigla VARCHAR(10) NOT NULL COMMENT 'AQ, CA, AD, BG',
  denominazione VARCHAR(100) NOT NULL COMMENT 'Accordo quadro, contratto applicativo, affidamento diretto, bando di gara',
  iri VARCHAR(255) NULL COMMENT 'IRI nell''ontologia (D25)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_tipi_contratto_uuid (uuid),
  UNIQUE KEY uq_tipi_contratto_sigla (sigla),
  KEY ix_tipi_contratto_valido_al (valido_al)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Vocabolario dei tipi di contratto (accordo quadro, contratto applicativo, affidamento diretto, bando di gara). [AURA 0029]';

-- ---------------------------------------------------------------- operatori
CREATE TABLE IF NOT EXISTS operatori (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  denominazione VARCHAR(200) NOT NULL COMMENT 'Ragione sociale, oppure nome e cognome del professionista',
  tipo VARCHAR(20) NOT NULL COMMENT 'impresa, professionista, ente',
  partita_iva VARCHAR(11) NULL,
  codice_fiscale VARCHAR(16) NULL,
  pec VARCHAR(150) NULL,
  indirizzo VARCHAR(200) NULL COMMENT 'Sede legale o studio',
  localita VARCHAR(100) NULL,
  ordine_professionale VARCHAR(100) NULL COMMENT 'Solo professionisti',
  numero_iscrizione VARCHAR(30) NULL,
  bitrix_company_id INT NULL COMMENT 'Id dell''Azienda di Bitrix con la stessa partita IVA, se esiste (D82)',
  bitrix_contact_id INT NULL COMMENT 'Id del Contatto di Bitrix del professionista, se esiste (D82)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_operatori_uuid (uuid),
  UNIQUE KEY uq_operatori_partita_iva (partita_iva),
  KEY ix_operatori_valido_al (valido_al),
  CONSTRAINT ck_operatori_tipo CHECK (tipo IS NULL OR tipo IN ('impresa', 'professionista', 'ente')),
  CONSTRAINT ck_operatori_partita_iva_formato CHECK (partita_iva IS NULL OR REGEXP_LIKE(partita_iva, '^[0-9]{11}$', 'c'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Operatori economici (imprese, professionisti, enti) affidatari dei contratti. Autorevole qui (D70); in Bitrix Aziende e Contatti sono autorevoli e gestiti dai RUP (D82): nessuna copia. [AURA 0029]';

-- ---------------------------------------------------------------- rup
-- Nell'archivio originale la creava NocoBase (D82, 24/10/2026) con la collazione predefinita del database
-- (utf8mb4_0900_ai_ci, diversa dalle altre tabelle: i trigger confrontano le e-mail con COLLATE esplicito);
-- colonne titolo e nome_firma dello script titolo_rup_2026-10-28; created_at e updated_at con un valore
-- predefinito (nell'archivio originale erano NOT NULL senza: «Field 'created_at' doesn't have a default value»).
CREATE TABLE IF NOT EXISTS rup (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nome VARCHAR(255) NULL COMMENT 'Nome e cognome del RUP',
  email VARCHAR(255) NULL COMMENT 'E-mail: chiave usata da contratti.rup_email (il trigger dei contratti rifiuta e-mail non presenti qui)',
  attivo TINYINT(1) NULL DEFAULT 1 COMMENT 'Vuoto o 1 = attivo; 0 = non proposto nelle scelte',
  titolo VARCHAR(20) NULL COMMENT 'Titolo per i documenti (Ing., Arch., Geom....)',
  nome_firma VARCHAR(150) NULL COMMENT 'Nome per i documenti (titolo + nome)',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_rup_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='RUP dei contratti (e-mail = chiave di contratti.rup_email); anagrafica per gli atti in rup_anagrafica (0093). [AURA 0029]';

-- ---------------------------------------------------------------- codici_appalti
-- Nell'archivio originale la creava il servizio di documenti con le API di NocoBase (D73); riferimento_normativo
-- e urn_normattiva da registra_aura_v10.py. Tabella unica dei codici degli appalti (decisione del 29/11/2026).
CREATE TABLE IF NOT EXISTS codici_appalti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice VARCHAR(255) NOT NULL COMMENT 'Es. D36C',
  denominazione VARCHAR(255) NULL,
  vigente_dal DATE NULL COMMENT 'Si applica alle procedure avviate da questa data',
  vigente_al DATE NULL COMMENT 'Ultimo giorno; vuoto se in vigore',
  riferimento_normativo VARCHAR(255) NULL,
  urn_normattiva VARCHAR(255) NULL,
  note TEXT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_codici_appalti_codice (codice)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Codici degli appalti (D.Lgs. 163/2006, 50/2016, 36/2023 e correttivi) con la vigenza: il contratto prende quello vigente all avvio della procedura. [AURA 0029]';

-- ---------------------------------------------------------------- classificazioni
CREATE TABLE IF NOT EXISTS classificazioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sigla VARCHAR(10) NOT NULL COMMENT 'Es. VVF',
  denominazione VARCHAR(100) NOT NULL,
  criterio TEXT NULL COMMENT 'Regola per i casi dubbi',
  ordine SMALLINT NULL,
  bitrix_id INT NULL COMMENT 'Id dell''elemento specchio in Bitrix',
  iri VARCHAR(255) NULL COMMENT 'IRI nell''ontologia (D25)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_classificazioni_uuid (uuid),
  UNIQUE KEY uq_classificazioni_sigla (sigla),
  KEY ix_classificazioni_valido_al (valido_al)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Classificazioni funzionali degli interventi. Autorevole qui; specchio in Bitrix. [AURA 0029]';

-- ---------------------------------------------------------------- contratti
CREATE TABLE IF NOT EXISTS contratti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice VARCHAR(6) NULL COMMENT 'AAXNN: anno, categoria, progressivo (2 cifre, 3 oltre 99) assegnato dal trigger alla creazione; utenze AAU + MT, BT, GN, GC o AA, scritto a mano. Facoltativo solo per NocoBase; non si cambia',
  anno SMALLINT NOT NULL COMMENT 'Anno a 4 cifre; per le utenze l''anno N del contratto attivo dall''anno N+1',
  categoria CHAR(1) NOT NULL COMMENT 'F forniture, L lavori, I incarichi, S servizi, E incarichi energy, U utenze, P patrimonio, O occasionali, R PNRR, A emergenze e calamità',
  progressivo SMALLINT NULL COMMENT 'Per anno e categoria, mai riusato; vuoto per le utenze',
  sigla_operatore VARCHAR(4) NOT NULL DEFAULT 'XX' COMMENT 'Iniziali dell''operatore interno, fisse dalla creazione; XX = non assegnato',
  oggetto_breve VARCHAR(40) NOT NULL COMMENT 'Parte finale del nome della cartella (AAXNN_SIGLA_OggettoBreve)',
  titolo VARCHAR(255) NOT NULL COMMENT 'Oggetto del contratto',
  tipo_contratto_id BIGINT UNSIGNED NULL,
  classificazione_id BIGINT UNSIGNED NULL COMMENT 'Classificazione del contratto (D98, tipologia_contratti_2026-10-28)',
  padre_id BIGINT UNSIGNED NULL COMMENT 'Il contratto applicativo punta al suo accordo quadro',
  stato VARCHAR(20) NOT NULL DEFAULT 'pianificazione' COMMENT 'Fase del contratto (D82): pianificazione, istruttoria, gara, affidamento, esecuzione, sospensione, collaudo, verifica, consegna, chiusura, revoca; incarichi solo affidamento, esecuzione, consegna, verifica, chiusura, revoca',
  operatore_id BIGINT UNSIGNED NULL COMMENT 'Impresa o professionista affidatario',
  cig VARCHAR(10) NULL,
  cup VARCHAR(15) NULL,
  importo DECIMAL(14,2) NULL COMMENT 'Importo contrattuale',
  determina_numero VARCHAR(30) NULL,
  determina_data DATE NULL,
  data_inizio DATE NULL,
  data_fine DATE NULL,
  rup_email VARCHAR(255) NULL COMMENT 'RUP (D82, 24/10/2026): e-mail, chiave verso la tabella rup; il trigger rifiuta e-mail non in rup',
  codice_appalti_id BIGINT UNSIGNED NULL COMMENT 'Codice degli appalti vigente alla nascita del contratto (codici_appalti)',
  data_avvio_procedura DATE NULL COMMENT 'Data di avvio della procedura (decide il codice degli appalti)',
  percorso_cartella VARCHAR(400) NULL COMMENT 'Cartella del contratto: CONTRATTI\\AA\\X\\AAXNN_SIGLA_OggettoBreve',
  bitrix_id INT NULL COMMENT 'Id dell''elemento specchio in Bitrix (Contratti, oppure Incarichi per le categorie I ed E)',
  createdById BIGINT UNSIGNED NULL COMMENT 'Utente NocoBase che ha creato la riga (campo di sistema «Creato da»; nome fisso imposto da NocoBase)',
  updatedById BIGINT UNSIGNED NULL COMMENT 'Utente NocoBase dell''ultima modifica (campo di sistema «Modificato da»; nome fisso imposto da NocoBase)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contratti_uuid (uuid),
  UNIQUE KEY uq_contratti_codice (codice),
  KEY ix_contratti_tipo_contratto_id (tipo_contratto_id),
  CONSTRAINT fk_contratti_tipo_contratto_id FOREIGN KEY (tipo_contratto_id) REFERENCES tipi_contratto (id),
  KEY ix_contratti_classificazione_id (classificazione_id),
  CONSTRAINT fk_contratti_classificazione_id FOREIGN KEY (classificazione_id) REFERENCES classificazioni (id),
  KEY ix_contratti_codice_appalti_id (codice_appalti_id),
  CONSTRAINT fk_contratti_codice_appalti_id FOREIGN KEY (codice_appalti_id) REFERENCES codici_appalti (id),
  KEY ix_contratti_padre_id (padre_id),
  CONSTRAINT fk_contratti_padre_id FOREIGN KEY (padre_id) REFERENCES contratti (id),
  KEY ix_contratti_operatore_id (operatore_id),
  CONSTRAINT fk_contratti_operatore_id FOREIGN KEY (operatore_id) REFERENCES operatori (id),
  KEY ix_contratti_valido_al (valido_al),
  UNIQUE KEY uq_contratti_progressivo (anno, categoria, progressivo),
  KEY ix_contratti_stato (stato),
  CONSTRAINT ck_contratti_categoria CHECK (categoria IS NULL OR categoria IN ('F', 'L', 'I', 'S', 'E', 'U', 'P', 'O', 'R', 'A')),
  CONSTRAINT ck_contratti_stato CHECK (stato IS NULL OR stato IN ('pianificazione', 'istruttoria', 'gara', 'affidamento', 'esecuzione', 'sospensione', 'collaudo', 'verifica', 'consegna', 'chiusura', 'revoca')),
  CONSTRAINT ck_contratti_anno CHECK (anno BETWEEN 2000 AND 2099),
  CONSTRAINT ck_contratti_codice_formato CHECK (codice IS NULL OR REGEXP_LIKE(codice, '^[0-9]{2}([FLISEPORA][0-9]{2,3}|U(MT|BT|GN|GC|AA))$', 'c')),
  CONSTRAINT ck_contratti_sigla_operatore_formato CHECK (sigla_operatore IS NULL OR REGEXP_LIKE(sigla_operatore, '^[A-Z]{2,4}$', 'c'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Contratti di tutte le categorie, incarichi professionali compresi, con codice AAXNN e fase (D82). Autorevole qui (D70); specchio in Bitrix (Contratti, Incarichi). [AURA 0029]';

-- ---------------------------------------------------------------- contratti_storico
CREATE TABLE IF NOT EXISTS contratti_storico (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  contratto_id BIGINT UNSIGNED NOT NULL,
  campo VARCHAR(60) NOT NULL COMMENT 'Colonna modificata',
  valore_prima TEXT NULL,
  valore_dopo TEXT NULL,
  modificato_da_utente VARCHAR(60) NULL COMMENT 'modificato_da del contratto se valorizzato, altrimenti l''utente MySQL',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_contratti_storico_uuid (uuid),
  KEY ix_contratti_storico_contratto_id (contratto_id),
  CONSTRAINT fk_contratti_storico_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id),
  KEY ix_contratti_storico_valido_al (valido_al)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Storico delle modifiche dei contratti, scritto da un trigger: una riga per campo modificato. [AURA 0029]';

-- ---------------------------------------------------------------- interventi
CREATE TABLE IF NOT EXISTS interventi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  bitrix_id INT NOT NULL COMMENT 'Id dell''elemento in Bitrix',
  codice VARCHAR(20) NULL COMMENT 'I<AA>-<progressivo>',
  titolo VARCHAR(255) NOT NULL,
  categoria VARCHAR(10) NOT NULL COMMENT 'lavori, servizi, forniture',
  stato VARCHAR(60) NULL COMMENT 'Fase di avanzamento (pipeline di Bitrix, cambiata dal RUP)',
  contratto_id BIGINT UNSIGNED NULL COMMENT 'Contratto (collegato in Bitrix allo specchio del contratto)',
  sede_id BIGINT UNSIGNED NULL COMMENT 'Una sola sede per intervento',
  classificazione_id BIGINT UNSIGNED NULL,
  data_inizio DATE NULL,
  data_fine DATE NULL,
  importo DECIMAL(14,2) NULL,
  ordine_di_lavoro VARCHAR(30) NULL COMMENT 'Non univoco fra contratti',
  rup_nome VARCHAR(100) NULL COMMENT 'Solo il nome, nessun recapito',
  sincronizzato_il DATETIME NOT NULL COMMENT 'Ultimo allineamento con Bitrix',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_interventi_uuid (uuid),
  UNIQUE KEY uq_interventi_bitrix_id (bitrix_id),
  KEY ix_interventi_contratto_id (contratto_id),
  CONSTRAINT fk_interventi_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id),
  KEY ix_interventi_sede_id (sede_id),
  CONSTRAINT fk_interventi_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_interventi_classificazione_id (classificazione_id),
  CONSTRAINT fk_interventi_classificazione_id FOREIGN KEY (classificazione_id) REFERENCES classificazioni (id),
  KEY ix_interventi_valido_al (valido_al),
  CONSTRAINT ck_interventi_categoria CHECK (categoria IS NULL OR categoria IN ('lavori', 'servizi', 'forniture'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Specchio in sola lettura degli Interventi di Bitrix24 (lavori, servizi, forniture), con la fase di avanzamento cambiata dal RUP. [AURA 0029]';

-- ---------------------------------------------------------------- ruoli
CREATE TABLE IF NOT EXISTS ruoli (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  bitrix_id INT NOT NULL COMMENT 'Id dell''elemento in Bitrix',
  titolo VARCHAR(255) NOT NULL,
  tipo_ruolo VARCHAR(100) NULL COMMENT 'Es. Direttore dei lavori, Coordinatore per la sicurezza in esecuzione',
  contratto_id BIGINT UNSIGNED NULL COMMENT 'Contratto del professionista a cui appartiene il ruolo (padre in Bitrix24); vuoto per i colleghi (D87)',
  intervento_id BIGINT UNSIGNED NULL COMMENT 'Non piu usato dal D87 (il ruolo non e collegato all intervento): resta vuoto',
  contratto_servito_id BIGINT UNSIGNED NULL COMMENT 'Contratto dell impresa servito dal ruolo (Bitrix24: Contratto servito, D87)',
  collega_nome VARCHAR(100) NULL COMMENT 'Collega interno titolare del ruolo (Bitrix24: Collega); solo il nome',
  stato VARCHAR(60) NULL COMMENT 'Fase del ruolo in Bitrix',
  data_inizio DATE NULL,
  data_fine DATE NULL,
  compenso DECIMAL(14,2) NULL,
  sincronizzato_il DATETIME NOT NULL COMMENT 'Ultimo allineamento con Bitrix',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_ruoli_uuid (uuid),
  UNIQUE KEY uq_ruoli_bitrix_id (bitrix_id),
  KEY ix_ruoli_contratto_id (contratto_id),
  CONSTRAINT fk_ruoli_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id),
  KEY ix_ruoli_intervento_id (intervento_id),
  CONSTRAINT fk_ruoli_intervento_id FOREIGN KEY (intervento_id) REFERENCES interventi (id),
  KEY ix_ruoli_contratto_servito_id (contratto_servito_id),
  CONSTRAINT fk_ruoli_contratto_servito_id FOREIGN KEY (contratto_servito_id) REFERENCES contratti (id),
  KEY ix_ruoli_valido_al (valido_al)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Specchio in sola lettura dei Ruoli di Bitrix24 (D87): ruolo nel contratto del professionista o di un collega, con il contratto servito. [AURA 0029]';

-- ---------------------------------------------------------------- tipi_ruolo
-- Nell'archivio originale la creava il servizio di documenti di NocoBase (D74, 18/10/2026); AURA ne legge le
-- colonne dallo schema reale (common/contratti/tipi_ruolo.py): nome (denominazione), codice, nomi_bitrix, fonte;
-- con valido_al «Elimina» chiude la voce invece di cancellarla.
CREATE TABLE IF NOT EXISTS tipi_ruolo (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice VARCHAR(20) NULL COMMENT 'Sigla, es. DLL, CSE',
  denominazione VARCHAR(255) NOT NULL COMMENT 'Es. Direttore dei lavori',
  nomi_bitrix TEXT NULL COMMENT 'Altri nomi dello stesso tipo (Bitrix24, documenti), separati da virgole',
  fonte VARCHAR(255) NULL COMMENT 'Riferimento normativo o provenienza della voce',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido',
  creato_da VARCHAR(60) NULL,
  modificato_da VARCHAR(60) NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  UNIQUE KEY uq_tipi_ruolo_codice (codice)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='Tipi di ruolo dei contratti (DL, DEC, CSP, CSE, collaudatore...); ruoli.tipo_ruolo ne contiene il nome. [AURA 0029]';

-- ---------------------------------------------------------------- tipi_documento
CREATE TABLE IF NOT EXISTS tipi_documento (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sigla VARCHAR(20) NOT NULL COMMENT 'Es. ASBUILT, DICO, DETERMINA, SAL',
  denominazione VARCHAR(100) NOT NULL,
  criterio_riconoscimento TEXT NULL COMMENT 'Schemi di nome file usati dall''agente',
  rilevante_default TINYINT(1) NOT NULL COMMENT 'Se i documenti di questo tipo nascono rilevanti',
  iri VARCHAR(255) NULL COMMENT 'IRI nell''ontologia (D25)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_tipi_documento_uuid (uuid),
  UNIQUE KEY uq_tipi_documento_sigla (sigla),
  KEY ix_tipi_documento_valido_al (valido_al)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Tassonomia dei tipi di documento (Art. 8.2 del piano). [AURA 0029]';

-- ---------------------------------------------------------------- modelli
CREATE TABLE IF NOT EXISTS modelli (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice VARCHAR(30) NOT NULL COMMENT 'Es. MOD_RUP; unico insieme alla versione',
  versione SMALLINT NOT NULL DEFAULT 1,
  denominazione VARCHAR(150) NOT NULL,
  descrizione TEXT NULL,
  tipo_documento_id BIGINT UNSIGNED NULL COMMENT 'Tipo dei documenti prodotti (ontologia)',
  fase_cartella VARCHAR(30) NULL COMMENT 'Cartella di fase in cui si salva la bozza, es. 03_Atto',
  stato VARCHAR(20) NOT NULL DEFAULT 'bozza' COMMENT 'bozza, verificato, pubblicato, ritirato. Solo l''approvatore pubblica',
  file_nome VARCHAR(255) NULL COMMENT 'Nome del file .docx; il file e'' nell''allegato di NocoBase',
  file_impronta CHAR(64) NULL COMMENT 'SHA-256 del file verificato',
  scheda JSON NULL COMMENT 'Campi del modello: nome, etichetta, tipo, obbligatorio, fonte (database, Bitrix, modulo, testo narrativo), aiuto',
  esito_verifica TEXT NULL COMMENT 'Rapporto dello strumento di verifica',
  verificato_il DATETIME NULL,
  autore VARCHAR(60) NULL,
  approvato_da VARCHAR(60) NULL,
  approvato_il DATETIME NULL,
  createdById BIGINT UNSIGNED NULL COMMENT 'Utente NocoBase che ha creato la riga (campo di sistema «Creato da»; nome fisso imposto da NocoBase)',
  updatedById BIGINT UNSIGNED NULL COMMENT 'Utente NocoBase dell''ultima modifica (campo di sistema «Modificato da»; nome fisso imposto da NocoBase)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_modelli_uuid (uuid),
  KEY ix_modelli_tipo_documento_id (tipo_documento_id),
  CONSTRAINT fk_modelli_tipo_documento_id FOREIGN KEY (tipo_documento_id) REFERENCES tipi_documento (id),
  KEY ix_modelli_valido_al (valido_al),
  UNIQUE KEY uq_modelli_codice_versione (codice, versione),
  CONSTRAINT ck_modelli_stato CHECK (stato IS NULL OR stato IN ('bozza', 'verificato', 'pubblicato', 'ritirato')),
  CONSTRAINT ck_modelli_versione CHECK (versione >= 1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Modelli Word del servizio di documenti (Art. 3.7): una riga per versione, con scheda dei campi, verifica e approvazione. [AURA 0029]';

-- ---------------------------------------------------------------- richieste_documenti
CREATE TABLE IF NOT EXISTS richieste_documenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  modello_id BIGINT UNSIGNED NOT NULL COMMENT 'Versione del modello usata',
  contratto_id BIGINT UNSIGNED NULL,
  intervento_id BIGINT UNSIGNED NULL,
  sede_id BIGINT UNSIGNED NULL,
  dati_inseriti JSON NULL COMMENT 'Campi compilati dall''operatore nel modulo',
  stato VARCHAR(20) NOT NULL DEFAULT 'in attesa' COMMENT 'in attesa, prodotta, errore',
  esito TEXT NULL COMMENT 'Messaggio del servizio: campi mancanti o errori',
  file_nome VARCHAR(255) NULL COMMENT 'Nome della bozza; il file e'' nell''allegato di NocoBase',
  file_impronta CHAR(64) NULL COMMENT 'SHA-256 della bozza',
  percorso_salvataggio VARCHAR(1024) NULL COMMENT 'Copia della bozza nella cartella di fase del contratto',
  prodotta_il DATETIME NULL,
  createdById BIGINT UNSIGNED NULL COMMENT 'Utente NocoBase che ha fatto la richiesta (campo di sistema «Creato da»; nome fisso imposto da NocoBase)',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_richieste_documenti_uuid (uuid),
  KEY ix_richieste_documenti_modello_id (modello_id),
  CONSTRAINT fk_richieste_documenti_modello_id FOREIGN KEY (modello_id) REFERENCES modelli (id),
  KEY ix_richieste_documenti_contratto_id (contratto_id),
  CONSTRAINT fk_richieste_documenti_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id),
  KEY ix_richieste_documenti_intervento_id (intervento_id),
  CONSTRAINT fk_richieste_documenti_intervento_id FOREIGN KEY (intervento_id) REFERENCES interventi (id),
  KEY ix_richieste_documenti_sede_id (sede_id),
  CONSTRAINT fk_richieste_documenti_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_richieste_documenti_valido_al (valido_al),
  CONSTRAINT ck_richieste_documenti_stato CHECK (stato IS NULL OR stato IN ('in attesa', 'prodotta', 'errore'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Richieste di documenti fatte da NocoBase: modello, contratto, dati inseriti ed esito. Fa da registro del servizio. [AURA 0029]';

-- ---------------------------------------------------------------- cartelle
CREATE TABLE IF NOT EXISTS cartelle (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  percorso VARCHAR(1024) NOT NULL COMMENT 'Percorso UNC completo',
  percorso_impronta CHAR(64) NOT NULL COMMENT 'Hash del percorso: un percorso lungo non si indicizza',
  oggetto_tipo VARCHAR(30) NOT NULL COMMENT 'contratto, intervento, incarico, progetto',
  contratto_id BIGINT UNSIGNED NULL COMMENT 'Per le cartelle dei contratti (anche incarichi)',
  oggetto_bitrix_id INT NULL COMMENT 'Id dell''elemento in Bitrix (interventi e progetti)',
  oggetto_codice VARCHAR(20) NULL COMMENT 'Copia di comodo, non autorevole',
  contenuto_impronta VARCHAR(255) NULL COMMENT 'Ritrova la cartella se viene spostata',
  marcatore_scritto_il DATETIME NULL,
  stato VARCHAR(20) NOT NULL COMMENT 'attiva, rotta, conflitto',
  associata_il DATETIME NOT NULL,
  associata_da VARCHAR(60) NOT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_cartelle_uuid (uuid),
  UNIQUE KEY uq_cartelle_percorso_impronta (percorso_impronta),
  KEY ix_cartelle_contratto_id (contratto_id),
  CONSTRAINT fk_cartelle_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id),
  KEY ix_cartelle_valido_al (valido_al),
  KEY ix_cartelle_oggetto (oggetto_tipo, oggetto_bitrix_id),
  CONSTRAINT ck_cartelle_stato CHECK (stato IS NULL OR stato IN ('attiva', 'rotta', 'conflitto')),
  CONSTRAINT ck_cartelle_oggetto_tipo CHECK (oggetto_tipo IS NULL OR oggetto_tipo IN ('contratto', 'intervento', 'incarico', 'progetto'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Cartelle del fileserver associate a un contratto (locale) o a un oggetto Bitrix. Scritta dall''agente. [AURA 0029]';

-- ---------------------------------------------------------------- documenti
CREATE TABLE IF NOT EXISTS documenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  cartella_id BIGINT UNSIGNED NULL COMMENT 'Vuoto per i file fuori dalle cartelle associate',
  percorso VARCHAR(1024) NOT NULL,
  percorso_impronta CHAR(64) NOT NULL COMMENT 'Hash del percorso',
  nome VARCHAR(255) NOT NULL,
  estensione VARCHAR(20) NULL,
  dimensione_byte BIGINT UNSIGNED NULL,
  data_modifica DATETIME NULL COMMENT 'Data del file sul fileserver',
  contenuto_impronta CHAR(64) NULL COMMENT 'SHA-256, solo sui rilevanti',
  tipo_documento_id BIGINT UNSIGNED NULL,
  rilevante TINYINT(1) NOT NULL COMMENT 'Si indicizza tutto, si interroga il sottoinsieme',
  visto_il DATETIME NOT NULL COMMENT 'Ultima scansione in cui il file era presente',
  stato VARCHAR(20) NOT NULL COMMENT 'presente, non piu trovato',
  uuid CHAR(36) NOT NULL DEFAULT (UUID()) COMMENT 'Chiave stabile verso l''esterno: non cambia mai',
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE) COMMENT 'Inizio validita''',
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale' COMMENT 'manuale, agente, bitrix, import',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL DEFAULT NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  note TEXT NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_documenti_uuid (uuid),
  UNIQUE KEY uq_documenti_percorso_impronta (percorso_impronta),
  KEY ix_documenti_cartella_id (cartella_id),
  CONSTRAINT fk_documenti_cartella_id FOREIGN KEY (cartella_id) REFERENCES cartelle (id),
  KEY ix_documenti_tipo_documento_id (tipo_documento_id),
  CONSTRAINT fk_documenti_tipo_documento_id FOREIGN KEY (tipo_documento_id) REFERENCES tipi_documento (id),
  KEY ix_documenti_valido_al (valido_al),
  KEY ix_documenti_rilevante (rilevante, stato),
  CONSTRAINT ck_documenti_stato CHECK (stato IS NULL OR stato IN ('presente', 'non piu trovato'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Documenti presenti nelle cartelle associate (solo metadati). Scritta dall''agente. [AURA 0029]';

-- ---------------------------------------------------------------- trigger
-- Controlli di coerenza (errore 45000 se il codice non e' coerente), codice dei contratti,
-- storico delle modifiche dei contratti.
DELIMITER $$

CREATE TRIGGER IF NOT EXISTS trg_ambiti_predefiniti_ins BEFORE INSERT ON ambiti FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_comuni_predefiniti_ins BEFORE INSERT ON comuni FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_sedi_predefiniti_ins BEFORE INSERT ON sedi FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
  SET NEW.dismessa = COALESCE(NEW.dismessa, 0);
END$$

CREATE TRIGGER IF NOT EXISTS trg_catasto_predefiniti_ins BEFORE INSERT ON catasto FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_padiglioni_predefiniti_ins BEFORE INSERT ON padiglioni FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_macro_categorie_asset_predefiniti_ins BEFORE INSERT ON macro_categorie_asset FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_categorie_asset_predefiniti_ins BEFORE INSERT ON categorie_asset FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_asset_predefiniti_ins BEFORE INSERT ON asset FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_tipi_contratto_predefiniti_ins BEFORE INSERT ON tipi_contratto FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_operatori_predefiniti_ins BEFORE INSERT ON operatori FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_contratti_predefiniti_ins BEFORE INSERT ON contratti FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
  SET NEW.stato = COALESCE(NEW.stato, 'pianificazione');
  SET NEW.sigla_operatore = COALESCE(NEW.sigla_operatore, 'XX');
END$$

CREATE TRIGGER IF NOT EXISTS trg_contratti_storico_predefiniti_ins BEFORE INSERT ON contratti_storico FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_classificazioni_predefiniti_ins BEFORE INSERT ON classificazioni FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_interventi_predefiniti_ins BEFORE INSERT ON interventi FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_ruoli_predefiniti_ins BEFORE INSERT ON ruoli FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_tipi_documento_predefiniti_ins BEFORE INSERT ON tipi_documento FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_modelli_predefiniti_ins BEFORE INSERT ON modelli FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
  SET NEW.stato = COALESCE(NEW.stato, 'bozza');
  SET NEW.versione = COALESCE(NEW.versione, 1);
END$$

CREATE TRIGGER IF NOT EXISTS trg_richieste_documenti_predefiniti_ins BEFORE INSERT ON richieste_documenti FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
  SET NEW.stato = COALESCE(NEW.stato, 'in attesa');
END$$

CREATE TRIGGER IF NOT EXISTS trg_cartelle_predefiniti_ins BEFORE INSERT ON cartelle FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_documenti_predefiniti_ins BEFORE INSERT ON documenti FOR EACH ROW
BEGIN
  SET NEW.uuid = COALESCE(NEW.uuid, UUID());
  SET NEW.valido_dal = COALESCE(NEW.valido_dal, CURRENT_DATE);
  SET NEW.origine = COALESCE(NEW.origine, 'manuale');
  SET NEW.creato_il = COALESCE(NEW.creato_il, NOW());
END$$

CREATE TRIGGER IF NOT EXISTS trg_sedi_coerenza_ins BEFORE INSERT ON sedi FOR EACH ROW
BEGIN
  DECLARE v_numero TINYINT;
  SELECT numero INTO v_numero FROM ambiti WHERE id = NEW.ambito_id;
  IF v_numero IS NOT NULL AND CAST(LEFT(NEW.codice, 1) AS UNSIGNED) <> v_numero THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice sede incoerente con l ambito: il primo carattere deve essere il numero dell ambito';
  END IF;
  IF NEW.comune_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM comuni WHERE id = NEW.comune_id AND ambito_id = NEW.ambito_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Comune incoerente con l ambito: il comune della sede deve appartenere allo stesso ambito';
  END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_sedi_coerenza_upd BEFORE UPDATE ON sedi FOR EACH ROW
BEGIN
  DECLARE v_numero TINYINT;
  SELECT numero INTO v_numero FROM ambiti WHERE id = NEW.ambito_id;
  IF v_numero IS NOT NULL AND CAST(LEFT(NEW.codice, 1) AS UNSIGNED) <> v_numero THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice sede incoerente con l ambito: il primo carattere deve essere il numero dell ambito';
  END IF;
  IF NEW.comune_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM comuni WHERE id = NEW.comune_id AND ambito_id = NEW.ambito_id) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Comune incoerente con l ambito: il comune della sede deve appartenere allo stesso ambito';
  END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_asset_coerenza_ins BEFORE INSERT ON asset FOR EACH ROW
BEGIN
  DECLARE v_sede VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  DECLARE v_cat CHAR(3) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  SELECT codice INTO v_sede FROM sedi WHERE id = NEW.sede_id;
  SELECT codice INTO v_cat FROM categorie_asset WHERE id = NEW.categoria_asset_id;
  IF v_sede IS NOT NULL AND LEFT(NEW.codice, 4) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice asset incoerente con la sede: i primi 4 caratteri devono coincidere con il codice della sede';
  END IF;
  IF v_cat IS NOT NULL AND SUBSTRING(NEW.codice, 6, 3) <> v_cat THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice asset incoerente con la categoria: i caratteri da 6 a 8 devono coincidere con il codice della categoria';
  END IF;
  IF NEW.locale IS NOT NULL AND v_sede IS NOT NULL AND LEFT(NEW.locale, 4) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice locale incoerente con la sede: i primi 4 caratteri devono coincidere con il codice della sede';
  END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_asset_coerenza_upd BEFORE UPDATE ON asset FOR EACH ROW
BEGIN
  DECLARE v_sede VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  DECLARE v_cat CHAR(3) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  SELECT codice INTO v_sede FROM sedi WHERE id = NEW.sede_id;
  SELECT codice INTO v_cat FROM categorie_asset WHERE id = NEW.categoria_asset_id;
  IF v_sede IS NOT NULL AND LEFT(NEW.codice, 4) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice asset incoerente con la sede: i primi 4 caratteri devono coincidere con il codice della sede';
  END IF;
  IF v_cat IS NOT NULL AND SUBSTRING(NEW.codice, 6, 3) <> v_cat THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice asset incoerente con la categoria: i caratteri da 6 a 8 devono coincidere con il codice della categoria';
  END IF;
  IF NEW.locale IS NOT NULL AND v_sede IS NOT NULL AND LEFT(NEW.locale, 4) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice locale incoerente con la sede: i primi 4 caratteri devono coincidere con il codice della sede';
  END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_padiglioni_coerenza_ins BEFORE INSERT ON padiglioni FOR EACH ROW
BEGIN
  DECLARE v_sede VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  SELECT codice INTO v_sede FROM sedi WHERE id = NEW.sede_id;
  IF v_sede IS NOT NULL AND LEFT(NEW.codice, 4) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice padiglione incoerente con la sede: i primi 4 caratteri devono coincidere con il codice della sede';
  END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_padiglioni_coerenza_upd BEFORE UPDATE ON padiglioni FOR EACH ROW
BEGIN
  DECLARE v_sede VARCHAR(10) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
  SELECT codice INTO v_sede FROM sedi WHERE id = NEW.sede_id;
  IF v_sede IS NOT NULL AND LEFT(NEW.codice, 4) <> v_sede THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice padiglione incoerente con la sede: i primi 4 caratteri devono coincidere con il codice della sede';
  END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_contratti_codice_ins BEFORE INSERT ON contratti FOR EACH ROW
BEGIN
  DECLARE v_prog SMALLINT;
  IF NEW.categoria = 'U' THEN
    IF NEW.codice IS NULL THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Utenze: il codice (AAU seguito da MT, BT, GN, GC o AA) va scritto da chi registra il contratto';
    END IF;
    SET NEW.progressivo = NULL;
  ELSE
    IF NEW.progressivo IS NULL AND NEW.codice IS NOT NULL THEN
      SET NEW.progressivo = CAST(SUBSTRING(NEW.codice, 4) AS UNSIGNED);
    END IF;
    IF NEW.progressivo IS NULL THEN
      SELECT COALESCE(MAX(progressivo), 0) + 1 INTO v_prog FROM contratti
       WHERE anno = NEW.anno AND categoria = NEW.categoria;
    -- due inserimenti simultanei con lo stesso numero sono respinti da uq_contratti_progressivo:
    -- chi riceve l'errore ripete il salvataggio
      SET NEW.progressivo = v_prog;
    END IF;
    IF NEW.codice IS NULL THEN
      SET NEW.codice = CONCAT(LPAD(MOD(NEW.anno, 100), 2, '0'), NEW.categoria, LPAD(NEW.progressivo, IF(NEW.progressivo > 99, 3, 2), '0'));
    END IF;
    IF CAST(SUBSTRING(NEW.codice, 4) AS UNSIGNED) <> NEW.progressivo THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice contratto incoerente con il progressivo';
    END IF;
  END IF;
  IF LEFT(NEW.codice, 2) <> LPAD(MOD(NEW.anno, 100), 2, '0') OR SUBSTRING(NEW.codice, 3, 1) <> NEW.categoria THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice contratto incoerente con anno o categoria: AAXNN';
  END IF;
  -- RUP: l'e-mail deve essere nella tabella rup (24/10/2026)
  IF NEW.rup_email IS NOT NULL THEN
    IF NOT EXISTS (SELECT 1 FROM rup WHERE rup.email COLLATE utf8mb4_unicode_ci = NEW.rup_email COLLATE utf8mb4_unicode_ci) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'RUP non presente nella tabella RUP: sceglierlo dall elenco (rup_email)';
    END IF;
  END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_contratti_codice_upd BEFORE UPDATE ON contratti FOR EACH ROW
BEGIN
  IF NOT (NEW.codice <=> OLD.codice) OR NOT (NEW.anno <=> OLD.anno) OR NOT (NEW.categoria <=> OLD.categoria)
     OR NOT (NEW.progressivo <=> OLD.progressivo) OR NOT (NEW.sigla_operatore <=> OLD.sigla_operatore) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Codice, anno, categoria, progressivo e sigla del contratto sono fissi dalla creazione';
  END IF;
  IF NEW.rup_email IS NOT NULL AND NOT (NEW.rup_email <=> OLD.rup_email) THEN
    IF NOT EXISTS (SELECT 1 FROM rup WHERE rup.email COLLATE utf8mb4_unicode_ci = NEW.rup_email COLLATE utf8mb4_unicode_ci) THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'RUP non presente nella tabella RUP: sceglierlo dall elenco (rup_email)';
    END IF;
  END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_contratti_storico_upd AFTER UPDATE ON contratti FOR EACH ROW
BEGIN
  DECLARE v_utente VARCHAR(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci DEFAULT NULL;
  -- installazione nuova: nessuna tabella users di NocoBase (quella di AURA e' un'altra), l'utente e'
  -- modificato_da (scritto da AURA a ogni modifica) o l'utente MySQL; le copie notturne (v8) restano
  IF SUBSTRING_INDEX(USER(), '@', 1) = 'flussi_patrimonio' THEN
    SET v_utente = COALESCE(NEW.modificato_da, 'copie_notturne');
  ELSE
    SET v_utente = COALESCE(NEW.modificato_da, SUBSTRING_INDEX(USER(), '@', 1));
  END IF;
  IF NOT (NEW.titolo <=> OLD.titolo) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'titolo', OLD.titolo, NEW.titolo, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.oggetto_breve <=> OLD.oggetto_breve) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'oggetto_breve', OLD.oggetto_breve, NEW.oggetto_breve, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.tipo_contratto_id <=> OLD.tipo_contratto_id) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'tipo_contratto_id', OLD.tipo_contratto_id, NEW.tipo_contratto_id, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.padre_id <=> OLD.padre_id) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'padre_id', OLD.padre_id, NEW.padre_id, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.stato <=> OLD.stato) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'stato', OLD.stato, NEW.stato, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.operatore_id <=> OLD.operatore_id) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'operatore_id', OLD.operatore_id, NEW.operatore_id, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.cig <=> OLD.cig) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'cig', OLD.cig, NEW.cig, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.cup <=> OLD.cup) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'cup', OLD.cup, NEW.cup, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.importo <=> OLD.importo) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'importo', OLD.importo, NEW.importo, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.determina_numero <=> OLD.determina_numero) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'determina_numero', OLD.determina_numero, NEW.determina_numero, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.determina_data <=> OLD.determina_data) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'determina_data', OLD.determina_data, NEW.determina_data, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.data_inizio <=> OLD.data_inizio) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'data_inizio', OLD.data_inizio, NEW.data_inizio, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.data_fine <=> OLD.data_fine) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'data_fine', OLD.data_fine, NEW.data_fine, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.rup_email <=> OLD.rup_email) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'rup_email', OLD.rup_email, NEW.rup_email, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.percorso_cartella <=> OLD.percorso_cartella) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'percorso_cartella', OLD.percorso_cartella, NEW.percorso_cartella, v_utente, 'trigger', v_utente);
  END IF;
  IF NOT (NEW.valido_al <=> OLD.valido_al) THEN
    INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente, origine, creato_da)
    VALUES (NEW.id, 'valido_al', OLD.valido_al, NEW.valido_al, v_utente, 'trigger', v_utente);
  END IF;
END$$

DELIMITER ;

-- ---------------------------------------------------------------- dati iniziali
-- Solo nelle tabelle create da questo file ([AURA 0029] nel commento della tabella) e ancora vuote:
-- in produzione (tabelle dell'archivio) non si inserisce nulla.
DROP PROCEDURE IF EXISTS aura_0029_dati_iniziali;
DELIMITER $$
CREATE PROCEDURE aura_0029_dati_iniziali()
BEGIN
  DECLARE v_nata INT;

  SELECT COUNT(*) INTO v_nata FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
     AND TABLE_NAME = 'tipi_contratto' AND TABLE_COMMENT LIKE '%[AURA 0029]%';
  IF v_nata = 1 AND NOT EXISTS (SELECT 1 FROM tipi_contratto) THEN
    -- AQ e CA servono alla 0107 e ai trigger del codice (0109); BG = gare (codice AAGNN); GS lo aggiunge la 0109
    INSERT INTO tipi_contratto (sigla, denominazione, origine, creato_da, modificato_da) VALUES
      ('AQ', 'Accordo quadro', 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('CA', 'Contratto applicativo', 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('AD', 'Affidamento diretto', 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('BG', 'Bando di gara', 'aura', 'migrazione 0029', 'migrazione 0029');
  END IF;

  SELECT COUNT(*) INTO v_nata FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
     AND TABLE_NAME = 'classificazioni' AND TABLE_COMMENT LIKE '%[AURA 0029]%';
  IF v_nata = 1 AND NOT EXISTS (SELECT 1 FROM classificazioni) THEN
    INSERT INTO classificazioni (sigla, denominazione, criterio, ordine, origine, creato_da, modificato_da) VALUES
      ('NUOV', 'Nuova realizzazione', 'Si realizza un manufatto o un impianto che prima non esisteva', 10, 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('RIST', 'Ristrutturazione', 'Si modifica l''assetto di spazi o impianti esistenti senza un obbligo normativo prevalente', 20, 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('MSTR', 'Manutenzione straordinaria', 'Si ripristina o si sostituisce a parita'' di funzione, oltre l''ordinario', 30, 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('ADEG', 'Adeguamento normativo', 'Discende da un obbligo di legge diverso dalla prevenzione incendi', 40, 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('VVF', 'Prevenzione incendi', 'E'' coinvolto il Comando dei Vigili del Fuoco: pratica, SCIA o parere', 50, 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('ENER', 'Efficientamento energetico', 'L''obiettivo prevalente e'' la riduzione dei consumi', 60, 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('SIC', 'Messa in sicurezza', 'Rimuove un rischio immediato per le persone o la continuita'' del servizio', 70, 'aura', 'migrazione 0029', 'migrazione 0029'),
      ('ALTR', 'Generale', 'Nessuna delle precedenti, oppure classificazione non indicata (valore predefinito)', 80, 'aura', 'migrazione 0029', 'migrazione 0029');
  END IF;

  SELECT COUNT(*) INTO v_nata FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
     AND TABLE_NAME = 'codici_appalti' AND TABLE_COMMENT LIKE '%[AURA 0029]%';
  IF v_nata = 1 AND NOT EXISTS (SELECT 1 FROM codici_appalti) THEN
    -- codici nazionali; la vigenza decide il codice di un contratto dalla data di avvio della procedura
    INSERT INTO codici_appalti (codice, denominazione, vigente_dal, vigente_al, riferimento_normativo, urn_normattiva, note) VALUES
      ('D163', 'Codice dei contratti pubblici (D.Lgs. 163/2006)', '2006-07-01', '2016-04-18',
       'D.Lgs. 12 aprile 2006, n. 163 (GU n. 100 del 2/5/2006, S.O. n. 107)', 'urn:nir:stato:decreto.legislativo:2006-04-12;163', NULL),
      ('D50', 'Codice dei contratti pubblici (D.Lgs. 50/2016)', '2016-04-19', '2017-05-19',
       'D.Lgs. 18 aprile 2016, n. 50 (GU n. 91 del 19/4/2016, S.O. n. 10)', 'urn:nir:stato:decreto.legislativo:2016-04-18;50', NULL),
      ('D50C', 'D.Lgs. 50/2016 dopo il correttivo (D.Lgs. 56/2017)', '2017-05-20', '2023-06-30',
       'D.Lgs. 18 aprile 2016, n. 50, come modificato dal D.Lgs. 19 aprile 2017, n. 56', 'urn:nir:stato:decreto.legislativo:2017-04-19;56',
       'Modifiche successive comprese in questa voce: D.L. 32/2019 «Sblocca cantieri» (conv. L. 55/2019), D.L. 76/2020 «Semplificazioni» (conv. L. 120/2020), D.L. 77/2021 «Semplificazioni-bis/PNRR» (conv. L. 108/2021).'),
      ('D36', 'Codice dei contratti pubblici (D.Lgs. 36/2023)', '2023-07-01', '2024-12-30',
       'D.Lgs. 31 marzo 2023, n. 36 (GU n. 77 del 31/3/2023, S.O. n. 12)', 'urn:nir:stato:decreto.legislativo:2023-03-31;36', NULL),
      ('D36C', 'D.Lgs. 36/2023 dopo il correttivo (D.Lgs. 209/2024)', '2024-12-31', NULL,
       'D.Lgs. 31 marzo 2023, n. 36, come modificato dal D.Lgs. 31 dicembre 2024, n. 209', 'urn:nir:stato:decreto.legislativo:2024-12-31;209', NULL);
  END IF;

  SELECT COUNT(*) INTO v_nata FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
     AND TABLE_NAME = 'tipi_ruolo' AND TABLE_COMMENT LIKE '%[AURA 0029]%';
  IF v_nata = 1 AND NOT EXISTS (SELECT 1 FROM tipi_ruolo) THEN
    -- elenco di riferimento di common/contratti/tipi_ruolo.py (RIFERIMENTO)
    INSERT INTO tipi_ruolo (codice, denominazione, nomi_bitrix, fonte, creato_da, modificato_da) VALUES
      ('IMP', 'Impresa affidataria', 'Impresa, Appaltatore, Operatore economico affidatario', 'Piano di sviluppo D74 (operatore economico del contratto)', 'migrazione 0029', 'migrazione 0029'),
      ('RUP', 'Responsabile unico del progetto', 'RUP, Responsabile unico del procedimento', 'Piano di sviluppo D74; D.Lgs. 36/2023, art. 15', 'migrazione 0029', 'migrazione 0029'),
      ('DLL', 'Direttore dei lavori', 'DL, Direttore lavori, Direzione dei lavori, Direzione lavori', 'Piano di sviluppo D74; D.Lgs. 36/2023, art. 114 e allegato II.14', 'migrazione 0029', 'migrazione 0029'),
      ('DEC', 'Direttore dell''esecuzione del contratto', 'Direttore dell''esecuzione, Direttore esecuzione contratto', 'Piano di sviluppo D74; D.Lgs. 36/2023, art. 114 e allegato II.14', 'migrazione 0029', 'migrazione 0029'),
      ('CSP', 'Coordinatore per la sicurezza in progettazione', 'Coordinatore per la sicurezza in fase di progettazione, Coordinatore per la progettazione', 'Piano di sviluppo D74; D.Lgs. 81/2008, artt. 89 e 91', 'migrazione 0029', 'migrazione 0029'),
      ('CSE', 'Coordinatore per la sicurezza in esecuzione', 'Coordinatore per la sicurezza in fase di esecuzione, Coordinatore per l''esecuzione dei lavori', 'Piano di sviluppo D74; D.Lgs. 81/2008, artt. 89 e 92', 'migrazione 0029', 'migrazione 0029'),
      ('PROG', 'Progettista', NULL, 'Piano di sviluppo D74; D.Lgs. 36/2023, art. 41 e allegato I.7', 'migrazione 0029', 'migrazione 0029'),
      ('COLL', 'Collaudatore', 'Collaudo, Commissione di collaudo', 'Piano di sviluppo D74; D.Lgs. 36/2023, art. 116 e allegato II.14', 'migrazione 0029', 'migrazione 0029'),
      ('DO', 'Direttore operativo', 'Direttore operativo dei lavori', 'AURA (DOMANDE_contratti.md); D.Lgs. 36/2023, allegato II.14', 'migrazione 0029', 'migrazione 0029'),
      ('IC', 'Ispettore di cantiere', NULL, 'AURA (DOMANDE_contratti.md); D.Lgs. 36/2023, allegato II.14', 'migrazione 0029', 'migrazione 0029'),
      ('VER', 'Verificatore del progetto', 'Verificatore, Verifica del progetto', 'AURA (DOMANDE_contratti.md); D.Lgs. 36/2023, art. 42 e allegato I.7', 'migrazione 0029', 'migrazione 0029');
  END IF;
END$$
DELIMITER ;
CALL aura_0029_dati_iniziali();
DROP PROCEDURE aura_0029_dati_iniziali;

-- controlli (attesi in un'installazione nuova: prima 0, tabelle 23, trigger 29 o più, tipi 4, classificazioni 8,
-- codici 5, tipi di ruolo 11; in produzione: prima 23, tabelle 23, il resto come prima di questo file)
SELECT @aura_0029_prima AS tabelle_prima,
       (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('ambiti', 'comuni',
          'sedi', 'catasto', 'padiglioni', 'macro_categorie_asset', 'categorie_asset', 'asset', 'tipi_contratto', 'operatori',
          'rup', 'codici_appalti', 'classificazioni', 'contratti', 'contratti_storico', 'interventi', 'ruoli', 'tipi_ruolo',
          'tipi_documento', 'modelli', 'richieste_documenti', 'cartelle', 'documenti')) AS tabelle_dopo,
       (SELECT COUNT(*) FROM information_schema.TRIGGERS WHERE TRIGGER_SCHEMA = DATABASE()) AS trigger_database,
       (SELECT COUNT(*) FROM tipi_contratto) AS tipi_contratto,
       (SELECT COUNT(*) FROM classificazioni) AS classificazioni,
       (SELECT COUNT(*) FROM codici_appalti) AS codici_appalti,
       (SELECT COUNT(*) FROM tipi_ruolo) AS tipi_ruolo;
