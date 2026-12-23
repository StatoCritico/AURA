-- AURA – Prev. incendi: adeguamento, SGSA, programma e documento di strategia (23/12/2026, migrazione 0190).
--
-- Tabelle nuove (modelli in common/prevenzione_incendi/strategia.py), tutte con le colonne di sistema (valido_al):
-- pi_strutture, pi_lotti, pi_finanziamenti, pi_interventi, pi_incarichi, pi_stime, pi_spese_sgsa, pi_sgsa, pi_addetti,
-- pi_formazione, pi_piani_emergenza, pi_eventi, pi_scadenze_legge, pi_riferimenti, pi_gruppo, pi_edizioni, pi_testi.
-- Righe iniziali: solo le scadenze di legge (D.M. 19/3/2015 con le proroghe). I dati dell'ente si importano dall'app.
-- Rieseguibile: nessuna tabella esistente cambia.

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


CREATE TABLE IF NOT EXISTS pi_strutture (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Solo se la struttura è un padiglione valutato da solo',
  denominazione VARCHAR(255) NOT NULL COMMENT 'Nome nel documento',
  tipologia VARCHAR(40) NOT NULL COMMENT 'Decide le scadenze di legge',
  percorso VARCHAR(40) NULL COMMENT 'Percorso di adeguamento',
  superficie_mq DECIMAL(10,2) NULL COMMENT 'Superficie m²',
  posti_letto INT NULL COMMENT 'Vuoto: quelli della sede',
  stato VARCHAR(40) NOT NULL COMMENT 'Stato',
  step_raggiunto SMALLINT NULL COMMENT 'Step raggiunto',
  percentuale DECIMAL(5,2) NULL COMMENT 'Vuota: calcolata dai lotti',
  data_scia_finale DATE NULL COMMENT 'SCIA finale',
  prossima_scadenza DATE NULL COMMENT 'Rinnovo di SCIA o CPI',
  sgsa TINYINT(1) NULL COMMENT 'Soggetta a SGSA',
  proprietario VARCHAR(120) NULL COMMENT 'Solo se l''immobile non è dell''ente',
  descrizione TEXT NULL COMMENT 'Va nella colonna «Stato adeguamento» o nel paragrafo dell''ospedale',
  nel_documento TINYINT(1) NOT NULL DEFAULT 1 COMMENT 'Nel documento',
  ordine SMALLINT NULL COMMENT 'Posizione nel documento',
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
  KEY ix_pi_strutture_sede_id (sede_id),
  CONSTRAINT fk_pi_strutture_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_pi_strutture_padiglione_id (padiglione_id),
  CONSTRAINT fk_pi_strutture_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Struttura del documento di strategia: una sede, o un suo padiglione valutato da solo. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_lotti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  struttura_id BIGINT UNSIGNED NOT NULL COMMENT 'Struttura',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Padiglione',
  nome VARCHAR(255) NOT NULL COMMENT 'Lotto o blocco',
  superficie_mq DECIMAL(10,2) NULL COMMENT 'Superficie m²',
  adeguato TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Adeguato',
  data_adeguamento DATE NULL COMMENT 'Adeguato il',
  step_previsto SMALLINT NULL COMMENT 'Step previsto',
  descrizione TEXT NULL COMMENT 'Descrizione',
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
  KEY ix_pi_lotti_struttura_id (struttura_id),
  CONSTRAINT fk_pi_lotti_struttura_id FOREIGN KEY (struttura_id) REFERENCES pi_strutture (id),
  KEY ix_pi_lotti_padiglione_id (padiglione_id),
  CONSTRAINT fk_pi_lotti_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Lotto o blocco della struttura, per la percentuale di superficie adeguata. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_finanziamenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nome VARCHAR(255) NOT NULL COMMENT 'Finanziamento',
  codice VARCHAR(60) NULL COMMENT 'Codice',
  fonte VARCHAR(150) NULL COMMENT 'Es. Stato/Regione, PNRR, fondi di manutenzione',
  anno SMALLINT NULL COMMENT 'Anno',
  importo DECIMAL(14,2) NULL COMMENT 'Importo €',
  stato VARCHAR(40) NULL COMMENT 'Stato',
  descrizione TEXT NULL COMMENT 'Descrizione',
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='pi_finanziamenti. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_interventi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  struttura_id BIGINT UNSIGNED NOT NULL COMMENT 'Struttura',
  lotto_id BIGINT UNSIGNED NULL COMMENT 'Lotto',
  descrizione TEXT NOT NULL COMMENT 'Intervento',
  categoria VARCHAR(40) NULL COMMENT 'Categoria',
  step SMALLINT NULL COMMENT 'Vuoto: adeguamento completo',
  importo DECIMAL(14,2) NULL COMMENT 'Importo stimato €',
  compreso_altrove TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Sì: non si somma nei totali',
  stato VARCHAR(40) NOT NULL DEFAULT 'Da programmare' COMMENT 'Stato',
  data_prevista DATE NULL COMMENT 'Fine prevista',
  finanziamento_id BIGINT UNSIGNED NULL COMMENT 'Finanziamento',
  contratto_id BIGINT UNSIGNED NULL COMMENT 'Contratto',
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
  KEY ix_pi_interventi_struttura_id (struttura_id),
  CONSTRAINT fk_pi_interventi_struttura_id FOREIGN KEY (struttura_id) REFERENCES pi_strutture (id),
  KEY ix_pi_interventi_lotto_id (lotto_id),
  CONSTRAINT fk_pi_interventi_lotto_id FOREIGN KEY (lotto_id) REFERENCES pi_lotti (id),
  KEY ix_pi_interventi_finanziamento_id (finanziamento_id),
  CONSTRAINT fk_pi_interventi_finanziamento_id FOREIGN KEY (finanziamento_id) REFERENCES pi_finanziamenti (id),
  KEY ix_pi_interventi_contratto_id (contratto_id),
  CONSTRAINT fk_pi_interventi_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Lavori di adeguamento con costo e scadenza di legge a cui servono. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_incarichi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  struttura_id BIGINT UNSIGNED NOT NULL COMMENT 'Struttura',
  oggetto VARCHAR(255) NOT NULL COMMENT 'Es. verifica con il Codice di prevenzione incendi, SCIA finale',
  professionista VARCHAR(150) NULL COMMENT 'Professionista',
  contratto_id BIGINT UNSIGNED NULL COMMENT 'Contratto',
  stato VARCHAR(40) NOT NULL DEFAULT 'Affidato' COMMENT 'Stato',
  data DATE NULL COMMENT 'Data',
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
  KEY ix_pi_incarichi_struttura_id (struttura_id),
  CONSTRAINT fk_pi_incarichi_struttura_id FOREIGN KEY (struttura_id) REFERENCES pi_strutture (id),
  KEY ix_pi_incarichi_contratto_id (contratto_id),
  CONSTRAINT fk_pi_incarichi_contratto_id FOREIGN KEY (contratto_id) REFERENCES contratti (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Incarico a un professionista antincendio. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_stime (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  anno SMALLINT NOT NULL COMMENT 'Anno',
  voce VARCHAR(255) NOT NULL COMMENT 'Voce',
  tipologia VARCHAR(40) NULL COMMENT 'Tipologia',
  step SMALLINT NULL COMMENT 'Step',
  importo DECIMAL(14,2) NULL COMMENT 'Importo €',
  destinatario VARCHAR(150) NULL COMMENT 'Comunicato a',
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Importi comunicati ad altri (es. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_spese_sgsa (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  anno SMALLINT NOT NULL COMMENT 'Anno',
  voce VARCHAR(255) NOT NULL COMMENT 'Voce',
  previsto DECIMAL(14,2) NULL COMMENT 'Previsto € (IVA compresa)',
  sostenuto DECIMAL(14,2) NULL COMMENT 'Sostenuto € (IVA compresa)',
  descrizione TEXT NULL COMMENT 'Es. ricompreso nel servizio di vigilanza',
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='pi_spese_sgsa. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_sgsa (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  struttura_id BIGINT UNSIGNED NULL COMMENT 'Struttura',
  denominazione VARCHAR(255) NOT NULL COMMENT 'Nome nel documento',
  ospedale TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Per i totali «Ospedali / Altre strutture»',
  addetti_squadra INT NULL COMMENT 'Addetti squadra (SQA)',
  tecnici_giorno INT NULL COMMENT 'Tecnici di giorno',
  tecnici_notte INT NULL COMMENT 'Tecnici di notte',
  sanitari_giorno INT NULL COMMENT 'Sanitari/amministrativi di giorno',
  sanitari_notte INT NULL COMMENT 'Sanitari/amministrativi di notte',
  addetti_compartimento INT NULL COMMENT 'Addetti di compartimento',
  locale_cge VARCHAR(255) NULL COMMENT 'Centro di gestione delle emergenze',
  ordine SMALLINT NULL COMMENT 'Posizione nel documento',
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
  KEY ix_pi_sgsa_sede_id (sede_id),
  CONSTRAINT fk_pi_sgsa_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_pi_sgsa_struttura_id (struttura_id),
  CONSTRAINT fk_pi_sgsa_struttura_id FOREIGN KEY (struttura_id) REFERENCES pi_strutture (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Struttura soggetta a SGSA: squadra antincendio e centro di gestione delle emergenze. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_addetti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  data DATE NOT NULL COMMENT 'Data',
  totale INT NOT NULL COMMENT 'Addetti designati',
  atto VARCHAR(255) NULL COMMENT 'Atto di designazione',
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Totale degli addetti antincendio designati, senza nomi. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_formazione (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  anno SMALLINT NOT NULL COMMENT 'Anno',
  tipo VARCHAR(40) NOT NULL COMMENT 'Tipo',
  corso VARCHAR(255) NOT NULL COMMENT 'Corso',
  codice VARCHAR(60) NULL COMMENT 'Codice corso',
  ore INT NULL COMMENT 'Ore',
  edizioni_previste INT NULL COMMENT 'Edizioni previste',
  edizioni_svolte INT NULL COMMENT 'Edizioni svolte',
  costo_previsto DECIMAL(14,2) NULL COMMENT 'Costo previsto €',
  costo_sostenuto DECIMAL(14,2) NULL COMMENT 'Costo sostenuto €',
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='pi_formazione. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_piani_emergenza (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  revisione VARCHAR(20) NULL COMMENT 'Revisione',
  data DATE NULL COMMENT 'Data',
  atto VARCHAR(255) NULL COMMENT 'Determina di adozione',
  prossima_revisione DATE NULL COMMENT 'Prossima revisione',
  documento VARCHAR(400) NULL COMMENT 'Percorso del file',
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
  KEY ix_pi_piani_emergenza_sede_id (sede_id),
  CONSTRAINT fk_pi_piani_emergenza_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='pi_piani_emergenza. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_eventi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL COMMENT 'Sede',
  padiglione_id BIGINT UNSIGNED NULL COMMENT 'Padiglione',
  data DATE NOT NULL COMMENT 'Data',
  gravita VARCHAR(40) NULL COMMENT 'Gravità',
  descrizione TEXT NOT NULL COMMENT 'Che cosa è successo',
  causa VARCHAR(255) NULL COMMENT 'Causa',
  gestione TEXT NULL COMMENT 'Come è stato gestito',
  segnalato_regione TINYINT(1) NULL COMMENT 'Inserito nel portale regionale',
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
  KEY ix_pi_eventi_sede_id (sede_id),
  CONSTRAINT fk_pi_eventi_sede_id FOREIGN KEY (sede_id) REFERENCES sedi (id),
  KEY ix_pi_eventi_padiglione_id (padiglione_id),
  CONSTRAINT fk_pi_eventi_padiglione_id FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Incendi e principi di incendio. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_scadenze_legge (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tipologia VARCHAR(40) NOT NULL COMMENT 'Tipologia',
  percorso VARCHAR(40) NOT NULL COMMENT 'Tutti, oppure «Progetto ante 2015»',
  step SMALLINT NOT NULL COMMENT 'Step',
  requisito VARCHAR(255) NULL COMMENT 'Requisito',
  percentuale INT NULL COMMENT 'Solo adeguamento per lotti',
  scadenza DATE NOT NULL COMMENT 'Scadenza',
  scadenza_precedente DATE NULL COMMENT 'Scadenza prima della proroga',
  norma VARCHAR(255) NULL COMMENT 'Fonte',
  da_verificare TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'Da verificare',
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
  UNIQUE KEY uq_pi_scadenze_legge (tipologia, percorso, step)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Scadenze del D. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_riferimenti (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  tipo VARCHAR(40) NOT NULL COMMENT 'Tipo',
  codice VARCHAR(120) NOT NULL COMMENT 'Codice o estremi',
  titolo VARCHAR(500) NULL COMMENT 'Titolo',
  data DATE NULL COMMENT 'Data',
  documento VARCHAR(400) NULL COMMENT 'Documento o indirizzo',
  ordine SMALLINT NULL COMMENT 'Posizione nel documento',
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='pi_riferimenti. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_gruppo (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  nome VARCHAR(150) NOT NULL COMMENT 'Con il titolo, es. Ing. Maria Rossi',
  unita VARCHAR(255) NULL COMMENT 'Unità operativa',
  ruolo VARCHAR(40) NOT NULL DEFAULT 'Componente' COMMENT 'Ruolo',
  utente VARCHAR(100) NULL COMMENT 'Nome utente o e-mail in AURA: solo il RTA in carica firma il documento',
  dal DATE NULL COMMENT 'Dal',
  al DATE NULL COMMENT 'Vuoto se è nel gruppo',
  ordine SMALLINT NULL COMMENT 'Posizione nel documento',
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Gruppo di lavoro della prevenzione incendi. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_edizioni (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  anno SMALLINT NOT NULL COMMENT 'Anno',
  codice VARCHAR(40) NULL COMMENT 'Codice del documento',
  revisione VARCHAR(10) NULL COMMENT 'Revisione',
  data_revisione DATE NULL COMMENT 'Data della revisione',
  titolo VARCHAR(255) NULL COMMENT 'Titolo',
  responsabile VARCHAR(150) NULL COMMENT 'Responsabile tecnico antincendio',
  stato VARCHAR(40) NOT NULL DEFAULT 'Bozza' COMMENT 'Stato',
  data_firma DATE NULL COMMENT 'Firmata il',
  documento VARCHAR(400) NULL COMMENT 'Percorso del PDF',
  istantanea JSON NULL COMMENT 'Dati al momento della firma',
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
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Edizione annuale del documento di strategia. [AURA 0190]';

CREATE TABLE IF NOT EXISTS pi_testi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  edizione_id BIGINT UNSIGNED NOT NULL COMMENT 'Edizione',
  codice VARCHAR(40) NOT NULL COMMENT 'Es. A3.1',
  titolo VARCHAR(255) NOT NULL COMMENT 'Titolo',
  livello SMALLINT NOT NULL DEFAULT 1 COMMENT 'Livello',
  testo TEXT NULL COMMENT 'Testo',
  ordine SMALLINT NULL COMMENT 'Posizione nel documento',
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
  KEY ix_pi_testi_edizione_id (edizione_id),
  CONSTRAINT fk_pi_testi_edizione_id FOREIGN KEY (edizione_id) REFERENCES pi_edizioni (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Paragrafo dell''edizione. [AURA 0190]';

-- Scadenze di legge
INSERT IGNORE INTO pi_scadenze_legge (tipologia, percorso, step, requisito, percentuale, scadenza, scadenza_precedente, norma, da_verificare, origine) VALUES
  ('Ambulatorio 500-1000 m²', 'Tutti', 1, 'Primo step', NULL, '2015-10-24', NULL, 'D.M. 19/3/2015', 0, 'import'),
  ('Ambulatorio 500-1000 m²', 'Tutti', 2, 'Secondo step', NULL, '2019-10-24', NULL, 'D.M. 19/3/2015', 0, 'import'),
  ('Ambulatorio 500-1000 m²', 'Tutti', 3, 'Adeguamento completo', NULL, '2022-10-24', NULL, 'D.M. 19/3/2015 e proroghe', 0, 'import'),
  ('Ambulatorio oltre 1000 m²', 'Tutti', 1, 'Primo step', NULL, '2016-04-24', NULL, 'D.M. 19/3/2015', 0, 'import'),
  ('Ambulatorio oltre 1000 m²', 'Tutti', 2, 'Secondo step', NULL, '2020-04-24', NULL, 'D.M. 19/3/2015', 0, 'import'),
  ('Ambulatorio oltre 1000 m²', 'Tutti', 3, 'Adeguamento completo', NULL, '2023-04-24', NULL, 'D.M. 19/3/2015 e proroghe', 0, 'import'),
  ('Oltre 25 posti letto', 'Tutti', 1, 'Primo step', NULL, '2016-04-24', NULL, 'D.M. 19/3/2015', 0, 'import'),
  ('Oltre 25 posti letto', 'Tutti', 2, 'Secondo step (per lotti: 30% della superficie)', 30, '2023-04-24', NULL, 'D.M. 19/3/2015 e D.L. 198/2022 conv. L. 14/2023', 0, 'import'),
  ('Oltre 25 posti letto', 'Tutti', 3, 'Terzo step (per lotti: 70% della superficie)', 70, '2027-04-24', '2026-04-24', 'D.L. 107/2026 conv. L. 152/2026, art. 13-octies c. 1', 0, 'import'),
  ('Oltre 25 posti letto', 'Tutti', 4, 'Adeguamento completo', 100, '2029-04-24', '2028-04-24', 'D.L. 107/2026 conv. L. 152/2026, art. 13-octies c. 1', 0, 'import'),
  ('Oltre 25 posti letto', 'Progetto ante 2015', 4, 'Completamento dei lavori del progetto approvato prima del D.M. 19/3/2015', NULL, '2029-04-24', '2028-04-24', 'D.L. 107/2026 conv. L. 152/2026, art. 13-octies', 1, 'import'),
  ('Oltre 25 posti letto', 'Progetto ante 2015', 5, 'Adempimento dell''art. 5 c. 2: SCIA finale o solo lettera b), interpretazioni discordi', NULL, '2026-12-31', NULL, 'D.L. 107/2026 conv. L. 152/2026, art. 13-octies c. 2', 1, 'import');

-- Verifica: 17 tabelle, 12 scadenze
SELECT 'tabelle della strategia' AS controllo, COUNT(*) AS righe FROM information_schema.TABLES
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('pi_strutture', 'pi_lotti', 'pi_interventi', 'pi_incarichi', 'pi_finanziamenti', 'pi_stime', 'pi_spese_sgsa', 'pi_sgsa', 'pi_addetti', 'pi_formazione', 'pi_piani_emergenza', 'pi_eventi', 'pi_scadenze_legge', 'pi_riferimenti', 'pi_gruppo', 'pi_edizioni', 'pi_testi')
UNION ALL SELECT 'pi_scadenze_legge', COUNT(*) FROM pi_scadenze_legge;
