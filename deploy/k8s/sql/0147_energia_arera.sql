-- AURA – Energia (23/12/2026, migrazione 0147): adempimenti verso ARERA e rendicontazioni annuali.
--
-- energia_arera_anagrafica: dati dell'ente nell'Anagrafica operatori (nessun codice fiscale di persone);
-- energia_arera_adempimenti: indagine annuale, contributo, comunicazione, separazione contabile, con le scadenze 2026;
-- energia_arera_produzioni: dati annuali di produzione di ogni impianto;
-- energia_rendicontazioni: registro delle comunicazioni annuali alla Regione.
-- Dopo la 0142 (energia_impianti). Rieseguibile: nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS energia_arera_anagrafica (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sezione VARCHAR(25) NOT NULL COMMENT 'operatore, attività, legale rappresentante, delegato',
  denominazione VARCHAR(200) NOT NULL COMMENT 'Ragione sociale, attività dichiarata o nome e cognome. Senza codice fiscale né documenti',
  dettaglio TEXT NULL COMMENT 'Es. identificativo operatore, raccolte delegate',
  dal DATE NULL COMMENT 'Dal',
  al DATE NULL COMMENT 'Al',
  data_variazione DATE NULL COMMENT 'Giorno in cui la variazione è certa e conosciuta: da qui decorrono i 15 giorni',
  termine_comunicazione DATE NULL COMMENT 'Ultima variazione + 15 giorni',
  data_comunicazione DATE NULL COMMENT 'Comunicata il',
  ricevuta VARCHAR(255) NULL COMMENT 'Ricevuta',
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Dati dell''ente nell''Anagrafica operatori di ARERA. [AURA 0147]';

CREATE TABLE IF NOT EXISTS energia_arera_adempimenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tipo VARCHAR(30) NOT NULL COMMENT 'indagine produttori, contributo, comunicazione contributo, separazione contabile, altro',
  anno SMALLINT NOT NULL COMMENT 'Anno dell''adempimento; i dati sono di norma dell''anno prima',
  descrizione VARCHAR(255) NULL COMMENT 'Descrizione',
  apertura DATE NULL COMMENT 'Apertura',
  scadenza DATE NULL COMMENT 'Scadenza',
  stato VARCHAR(20) NOT NULL DEFAULT 'da fare' COMMENT 'da verificare, da fare, in corso, inviato, non dovuto',
  data_invio DATE NULL COMMENT 'Inviato o versato il',
  ricevuta VARCHAR(255) NULL COMMENT 'Protocollo, CRO o percorso del file',
  ricavi_a1 NUMERIC(14,2) NULL COMMENT 'Solo contributo: ricavi del settore elettrico, voce A1',
  ricavi_a5 NUMERIC(14,2) NULL COMMENT 'Solo contributo: altri ricavi del settore elettrico, voce A5',
  importo NUMERIC(14,2) NULL COMMENT 'Quello calcolato dal portale di ARERA: AURA non lo calcola',
  fonte VARCHAR(255) NULL COMMENT 'Fonte della scadenza',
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
  KEY ix_energia_arera_adempimenti_scadenza (scadenza)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Scadenze verso ARERA. [AURA 0147]';

CREATE TABLE IF NOT EXISTS energia_arera_produzioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  anno SMALLINT NOT NULL COMMENT 'Anno dei dati',
  impianto_id BIGINT UNSIGNED NOT NULL COMMENT 'Impianto',
  stato_impianto VARCHAR(10) NULL COMMENT 'attivo, fermo',
  potenza_lorda_kw NUMERIC(12,3) NULL COMMENT 'Installata al 31/12',
  potenza_netta_kw NUMERIC(12,3) NULL COMMENT 'Potenza netta kW',
  generazione_lorda_kwh NUMERIC(16,0) NULL COMMENT 'Ai morsetti dei generatori',
  generazione_netta_kwh NUMERIC(16,0) NULL COMMENT 'Tolti i servizi ausiliari e le perdite dei trasformatori di centrale',
  combustibile VARCHAR(60) NULL COMMENT 'Combustibile',
  combustibile_quantita NUMERIC(16,1) NULL COMMENT 'm³ per i gassosi, tonnellate per solidi e liquidi',
  autoconsumi_kwh NUMERIC(16,0) NULL COMMENT 'Autoconsumi kWh',
  immissioni_kwh NUMERIC(16,0) NULL COMMENT 'Energia ceduta: GSE, contratti, rete',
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
  KEY ix_energia_arera_produzioni_anno (anno),
  KEY ix_energia_arera_produzioni_impianto (impianto_id),
  CONSTRAINT fk_energia_arera_produzioni_impianto FOREIGN KEY (impianto_id) REFERENCES energia_impianti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Dati annuali di produzione per ARERA. [AURA 0147]';

CREATE TABLE IF NOT EXISTS energia_rendicontazioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  destinatario VARCHAR(20) NOT NULL DEFAULT 'Regione' COMMENT 'Regione, Altro',
  anno SMALLINT NOT NULL COMMENT 'Anno',
  oggetto VARCHAR(255) NOT NULL COMMENT 'Oggetto',
  periodo VARCHAR(100) NULL COMMENT 'Es. anno 2025, primo semestre 2026',
  scadenza DATE NULL COMMENT 'Scadenza',
  stato VARCHAR(20) NOT NULL DEFAULT 'da preparare' COMMENT 'da preparare, in preparazione, inviata, da integrare, chiusa, non dovuta',
  data_invio DATE NULL COMMENT 'Data di invio',
  protocollo VARCHAR(60) NULL COMMENT 'Protocollo',
  file VARCHAR(400) NULL COMMENT 'Percorso del file inviato',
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
  KEY ix_energia_rendicontazioni_scadenza (scadenza)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Registro delle rendicontazioni annuali. [AURA 0147]';

-- Scadenze pubblicate da ARERA per il 2026, modificabili; lo stato va verificato dall'ufficio. Si inseriscono una sola volta
-- (anche se poi la riga è stata chiusa). Per il 2027 non ci sono date: si aggiungono quando ARERA le pubblica.
INSERT INTO energia_arera_adempimenti (tipo, anno, descrizione, apertura, scadenza, stato, fonte, origine)
SELECT 'indagine produttori', 2026, 'Dati tecnici dei produttori di elettricità e autoproduttori, anno 2025', '2026-03-19', '2026-04-09', 'da verificare',
       'https://www.arera.it/comunicati-operatore/dettaglio/indagine-annuale-sui-settori-regolati-26', 'import'
  FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM energia_arera_adempimenti WHERE tipo = 'indagine produttori' AND anno = 2026);
INSERT INTO energia_arera_adempimenti (tipo, anno, descrizione, apertura, scadenza, stato, fonte, origine)
SELECT 'contributo', 2026, 'Contributo di funzionamento 2026 sui ricavi 2025; fino a 100 € il versamento non è dovuto', NULL, '2026-12-14', 'da verificare',
       'https://www.arera.it/fileadmin/allegati/docs/26/382-2026-A.pdf', 'import'
  FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM energia_arera_adempimenti WHERE tipo = 'contributo' AND anno = 2026);
INSERT INTO energia_arera_adempimenti (tipo, anno, descrizione, apertura, scadenza, stato, fonte, origine)
SELECT 'comunicazione contributo', 2026, 'Comunicazione dei dati del contributo 2026, dovuta anche fino a 100 €', NULL, '2027-02-01', 'da verificare',
       'https://www.arera.it/fileadmin/allegati/docs/26/382-2026-A.pdf', 'import'
  FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM energia_arera_adempimenti WHERE tipo = 'comunicazione contributo' AND anno = 2026);

SELECT t.nome AS tabella, IF(x.TABLE_NAME IS NULL, 'MANCA', 'OK') AS esito
  FROM (SELECT 'energia_arera_anagrafica' AS nome
        UNION ALL SELECT 'energia_arera_adempimenti'
        UNION ALL SELECT 'energia_arera_produzioni'
        UNION ALL SELECT 'energia_rendicontazioni') t
  LEFT JOIN information_schema.TABLES x ON x.TABLE_SCHEMA = DATABASE() AND x.TABLE_NAME = t.nome;
