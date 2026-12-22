-- AURA – Trasparenza: registro degli obblighi di pubblicazione e confronto dei CIG con il sito (22/12/2026,
-- migrazione 0134).
--
-- 1. tr_obblighi: obblighi di pubblicazione dell'ente con norma, frequenza, responsabile, pagina dei dati, pagina del
--    portale di pubblicazione ed esito dell'ultimo controllo. L'elenco iniziale lo crea AURA alla prima apertura.
-- 2. tr_pubblicati: righe lette dalle tabelle dei contratti del sito (CIG, data, oggetto, link).
-- 3. tr_esclusioni: contratti di AURA da non pubblicare, con il motivo.
-- Rieseguibile: le tabelle si creano solo se mancano, nessun dato esistente cambia.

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

CREATE TABLE IF NOT EXISTS tr_obblighi (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    codice              VARCHAR(40) NOT NULL,
    titolo              VARCHAR(200) NOT NULL,
    norma               VARCHAR(255) NULL,
    frequenza           VARCHAR(12) NOT NULL DEFAULT 'tempestivo',  -- tempestivo | trimestrale | semestrale | annuale
    responsabile        VARCHAR(150) NULL,
    responsabile_email  VARCHAR(255) NULL,
    url                 VARCHAR(1000) NULL,                          -- pagina dove si leggono i dati
    url_portale         VARCHAR(1000) NULL,                          -- portale di pubblicazione, se è un altro sito
    filtro              VARCHAR(200) NULL,                           -- contano solo le righe con queste parole (a|b)
    tabella             VARCHAR(20) NULL,                            -- affidamenti | lavori | servizi_forniture | somma_urgenza
    ultima_manuale      DATE NULL,
    note                TEXT NULL,
    attivo              TINYINT(1) NOT NULL DEFAULT 1,
    ordine              INT NOT NULL DEFAULT 100,
    controllo           JSON NULL,
    controllo_portale   JSON NULL,
    controllato_il      DATETIME NULL,
    richiesto_il        DATETIME NULL,
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME NULL,
    UNIQUE KEY uq_tr_obblighi_codice (ente_id, codice),
    CONSTRAINT fk_tr_obblighi_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tr_pubblicati (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    ente_id         CHAR(36) NOT NULL,
    obbligo_id      INT NOT NULL,
    riga            VARCHAR(80) NOT NULL,                            -- identificativo della riga nella tabella del sito
    cig             VARCHAR(40) NULL,                                -- come scritto sul sito
    data            DATE NULL,
    tipo            VARCHAR(255) NULL,
    oggetto         TEXT NULL,
    link_bdncp      VARCHAR(1000) NULL,
    link_documento  VARCHAR(1000) NULL,
    link_dettaglio  VARCHAR(1000) NULL,
    UNIQUE KEY uq_tr_pubblicati_riga (obbligo_id, riga),
    KEY ix_tr_pubblicati_cig (ente_id, cig),
    CONSTRAINT fk_tr_pubblicati_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_tr_pubblicati_obbligo FOREIGN KEY (obbligo_id) REFERENCES tr_obblighi(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tr_esclusioni (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    ente_id         CHAR(36) NOT NULL,
    contratto_id    BIGINT NOT NULL,                                 -- contratti.id
    motivo          VARCHAR(255) NOT NULL,
    utente          VARCHAR(150) NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_tr_esclusioni (ente_id, contratto_id),
    CONSTRAINT fk_tr_esclusioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Verifica
SELECT 'tabelle della trasparenza' AS controllo, COUNT(*) AS valore FROM information_schema.TABLES
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME IN ('tr_obblighi', 'tr_pubblicati', 'tr_esclusioni');
