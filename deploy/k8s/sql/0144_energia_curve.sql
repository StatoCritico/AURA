-- AURA – Energia (23/12/2026, migrazione 0144): curve quartorarie e portali con l'accesso dell'utente.
--
-- energia_curve: indice delle curve, una riga per punto (POD o impianto), grandezza e mese. Le misure stanno nei file
--   compressi della cartella «energia» (Amministrazione -> Percorsi): curve/<codice>/<grandezza>/<AAAA-MM>.csv.gz.
-- energia_portali_lavori: scarichi da e-distribuzione e Acquirente Unico (servizio portali-energia). Nessuna
--   credenziale: password, codici e CAPTCHA li inserisce l'utente nella pagina del portale e non si registrano.
-- Gira dopo la 0142 (energia_impianti): la chiave esterna sull'impianto si aggiunge solo se la tabella c'è.
-- Rieseguibile: nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS energia_curve (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NULL,
  codice VARCHAR(40) NOT NULL COMMENT 'POD, o IMP e id dell''impianto per la produzione',
  impianto_id BIGINT UNSIGNED NULL,
  grandezza VARCHAR(30) NOT NULL COMMENT 'attiva_prelevata, attiva_immessa, reattiva_*, produzione',
  mese CHAR(7) NOT NULL COMMENT 'AAAA-MM',
  passo_minuti INT NOT NULL DEFAULT 15,
  intervalli_attesi INT NOT NULL COMMENT 'Con il cambio dell''ora: 23 o 25 ore nel giorno',
  intervalli_presenti INT NOT NULL,
  totale DECIMAL(16,3) NOT NULL COMMENT 'kWh, o kvarh per la reattiva',
  massimo DECIMAL(16,3) NULL COMMENT 'Valore massimo in 15 minuti',
  massimo_il DATETIME NULL COMMENT 'Inizio dell''intervallo, ora locale',
  f1 DECIMAL(16,3) NOT NULL,
  f2 DECIMAL(16,3) NOT NULL,
  f3 DECIMAL(16,3) NOT NULL,
  fonte VARCHAR(20) NOT NULL COMMENT 'ento, e_distribuzione, acquirente_unico, elyx, file',
  impronta CHAR(64) NOT NULL COMMENT 'SHA-256 del contenuto non compresso',
  aggiornato_il DATETIME NOT NULL,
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
  UNIQUE KEY uq_energia_curve (codice, grandezza, mese),
  KEY ix_energia_curve_sede (sede_id),
  KEY ix_energia_curve_impianto (impianto_id),
  CONSTRAINT fk_energia_curve_sede FOREIGN KEY (sede_id) REFERENCES sedi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Indice delle curve quartorarie. [AURA 0144]';

CREATE TABLE IF NOT EXISTS energia_portali_lavori (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  utente_id CHAR(36) NOT NULL COMMENT 'Utente di AURA che ha avviato il lavoro',
  utente VARCHAR(100) NOT NULL,
  canale VARCHAR(20) NOT NULL COMMENT 'e_distribuzione, acquirente_unico',
  lavoro_servizio VARCHAR(100) NULL,
  stato VARCHAR(12) NOT NULL DEFAULT 'in_coda' COMMENT 'in_coda, in_corso, in_pausa, completato, fermato, errore',
  messaggio VARCHAR(500) NULL,
  richiesta JSON NULL COMMENT 'Punti, periodo e grandezza',
  risultati JSON NULL COMMENT 'Esito di ogni punto e mese',
  totale INT NOT NULL DEFAULT 0,
  fatti INT NOT NULL DEFAULT 0,
  concluso_il DATETIME NULL COMMENT 'File archiviati e temporanei del servizio cancellati',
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
  KEY ix_energia_portali_lavori_utente (utente_id, stato)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Scarichi dai portali dell''energia. [AURA 0144]';

DROP PROCEDURE IF EXISTS aura_energia_0144;
DELIMITER $$
CREATE PROCEDURE aura_energia_0144()
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_impianti')
     AND NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
                     AND TABLE_NAME = 'energia_curve' AND CONSTRAINT_NAME = 'fk_energia_curve_impianto') THEN
    ALTER TABLE energia_curve ADD CONSTRAINT fk_energia_curve_impianto FOREIGN KEY (impianto_id) REFERENCES energia_impianti (id);
  END IF;
END$$
DELIMITER ;
CALL aura_energia_0144();
DROP PROCEDURE aura_energia_0144;

SELECT 'energia_curve' AS controllo,
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_curve'),
          'OK', 'MANCA') AS esito
UNION ALL
SELECT 'energia_portali_lavori',
       IF(EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'energia_portali_lavori'),
          'OK', 'MANCA')
UNION ALL
SELECT 'chiave esterna energia_curve -> energia_impianti (serve la 0142)',
       IF(EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE CONSTRAINT_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'energia_curve' AND CONSTRAINT_NAME = 'fk_energia_curve_impianto'), 'OK', 'MANCA');
