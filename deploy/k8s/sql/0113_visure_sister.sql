-- AURA, Patrimonio → Visure (19/12/2026, progettazione/aura_visure_sister.md, sezione 3): scarico delle visure e
-- delle mappe da SISTER o dalla Consultazione personale dell'Agenzia delle Entrate con il servizio `visure-sister`
-- (accesso assistito con lo SPID o la CIE dell'utente; AURA non vede né conserva le credenziali).
--   visure_lavori     un lavoro di scarico: utente AURA, canale (sister | personale), sessione e lavoro del
--                     servizio, stato, richiesta (elementi inviati e sede/riga catasto di ogni elemento), contatori;
--                     `concluso_il` si scrive quando tutti i file sono copiati nella cartella `visure` e il servizio
--                     ha cancellato i suoi temporanei;
--   visure_documenti  un esito per elemento e documento: file archiviato nella cartella `visure` (Amministrazione →
--                     Percorsi) con percorso relativo, impronta e dimensione; sede_id NULL per i file in `_prove`;
--                     anche gli esiti `non_disponibile` ed `errore` (senza percorso). Unico (ente_id, percorso): un
--                     file uguale scaricato di nuovo resta una riga sola (si aggiorna il lavoro).
-- La tabella `visure` di 0030 resta per «Allinea dati». Tabelle nuove, nessuna modifica alle altre: si può rilanciare.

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

CREATE TABLE IF NOT EXISTS visure_lavori (
    id                 INT AUTO_INCREMENT PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    utente_id          CHAR(36) NULL,                         -- utente AURA che ha avviato il lavoro
    utente             VARCHAR(100),                          -- nome utente (cartella _prove\<utente>)
    canale             VARCHAR(10) NOT NULL,                  -- sister | personale
    sessione_servizio  VARCHAR(100),                          -- sessione_id del servizio visure-sister
    lavoro_servizio    VARCHAR(100),                          -- lavoro_id del servizio
    stato              VARCHAR(12) NOT NULL DEFAULT 'in_coda', -- in_coda | in_corso | completato | fermato | errore
    messaggio          VARCHAR(500),
    richiesta          JSON,                                  -- documenti, catasto, sedi, elementi (con sede e riga catasto)
    totale             INT NOT NULL DEFAULT 0,                -- coppie elemento × documento
    fatti              INT NOT NULL DEFAULT 0,
    ok                 INT NOT NULL DEFAULT 0,
    non_disponibili    INT NOT NULL DEFAULT 0,
    errori             INT NOT NULL DEFAULT 0,
    creato_il          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    aggiornato_il      DATETIME NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    concluso_il        DATETIME NULL,                         -- file copiati e temporanei del servizio cancellati
    KEY ix_visure_lavori_ente (ente_id, creato_il),
    KEY ix_visure_lavori_servizio (lavoro_servizio),
    CONSTRAINT fk_visure_lavori_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri del database, come 0111_identifica.sql (chiave esterna su enti)

CREATE TABLE IF NOT EXISTS visure_documenti (
    id             INT AUTO_INCREMENT PRIMARY KEY,
    ente_id        CHAR(36) NOT NULL,
    lavoro_id      INT NULL,                                  -- visure_lavori.id (l'ultimo che ha prodotto il file)
    sede_id        BIGINT UNSIGNED NULL,                      -- sedi.id; NULL per i file in _prove
    catasto_id     BIGINT UNSIGNED NULL,                      -- catasto.id della riga da cui viene l'elemento
    chiave         VARCHAR(100),                              -- chiave dell'elemento nel lavoro
    documento      VARCHAR(20) NOT NULL,                      -- attuale_pdf | attuale_xml | storica_pdf | storica_xml |
                                                              -- planimetria | elaborato | mappa | mappa_vettoriale
    formato        VARCHAR(5),                                -- pdf | xml | cxf | dxf | zip
    percorso       VARCHAR(500) NULL,                         -- relativo alla cartella `visure`, separatore /
    sha256         CHAR(64),
    byte           BIGINT,
    esito          VARCHAR(16) NOT NULL DEFAULT 'ok',         -- ok | non_disponibile | errore
    messaggio      VARCHAR(500),
    scaricato_il   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_visure_documenti_percorso (ente_id, percorso),
    KEY ix_visure_documenti_sede (ente_id, sede_id, documento),
    KEY ix_visure_documenti_lavoro (lavoro_id),
    CONSTRAINT fk_visure_documenti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_visure_documenti_lavoro FOREIGN KEY (lavoro_id) REFERENCES visure_lavori(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- Verifica
SHOW TABLES LIKE 'visure_lavori';
SHOW TABLES LIKE 'visure_documenti';
