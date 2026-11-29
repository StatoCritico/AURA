-- Archivi → Aggiornamenti (progettazione/aura_pacchetti.md): fonti esterne da aggiornare (di
-- predefinito solo Normattiva, aggiornata ogni notte dal CronJob normattiva-sync) e lavori di
-- Archivi eseguiti dal worker sulla coda "archivi": "Aggiorna ora" di una fonte, scaricamento
-- del censimento MEF. Le fonti sono comuni a tutta l'installazione, come la libreria normativa.
-- Tabelle nuove, nessun dato esistente toccato: si può rilanciare.
CREATE TABLE IF NOT EXISTS fonti_aggiornamento (
    id               CHAR(36) PRIMARY KEY,
    codice           VARCHAR(40) NOT NULL,          -- normattiva, ...
    nome             VARCHAR(200) NOT NULL,
    url              VARCHAR(500),
    tipo             VARCHAR(30) NOT NULL,          -- NORMATTIVA (gestore del worker)
    descrizione      TEXT,
    pianificazione   VARCHAR(200),                  -- testo per l'utente (es. "ogni notte alle 2:30")
    attiva           BOOLEAN NOT NULL DEFAULT TRUE,
    predefinita      BOOLEAN NOT NULL DEFAULT FALSE, -- non eliminabile
    ultimo_avvio     TIMESTAMP NULL,
    ultimo_esito     VARCHAR(20),                   -- OK, PARZIALE, ERRORE
    ultimo_messaggio TEXT,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_fonti_aggiornamento_codice (codice)
) ENGINE=InnoDB;

INSERT IGNORE INTO fonti_aggiornamento (id, codice, nome, url, tipo, descrizione, pianificazione, predefinita)
VALUES (UUID(), 'normattiva', 'Normattiva', 'https://www.normattiva.it', 'NORMATTIVA',
        'Testi vigenti degli articoli della libreria normativa (API OpenData di Normattiva)',
        'ogni notte (CronJob normattiva-sync)', TRUE);

CREATE TABLE IF NOT EXISTS archivi_lavori (
    id             CHAR(36) PRIMARY KEY,
    ente_id        CHAR(36) NULL,                   -- ente che ha chiesto il lavoro
    utente_id      CHAR(36) NULL,
    tipo           VARCHAR(30) NOT NULL,            -- AGGIORNAMENTO, MEF_SCARICA, MEF_CARICA, MEF_SEDI, MEF_CATASTO
    fonte_id       CHAR(36) NULL,
    stato          VARCHAR(20) NOT NULL DEFAULT 'IN_CODA',  -- IN_CODA, IN_CORSO, COMPLETATA, ERRORE
    richiesta      JSON,
    risultato      JSON,
    errore         TEXT,
    tentativi      INT NOT NULL DEFAULT 0,
    worker         VARCHAR(100),
    avviato_il     TIMESTAMP NULL,
    completato_il  TIMESTAMP NULL,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY ix_archivi_lavori_stato (stato, created_at),
    KEY ix_archivi_lavori_tipo (tipo, created_at),
    FOREIGN KEY (fonte_id) REFERENCES fonti_aggiornamento(id) ON DELETE SET NULL,
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

SHOW TABLES LIKE 'fonti_aggiornamento';
SHOW TABLES LIKE 'archivi_lavori';
