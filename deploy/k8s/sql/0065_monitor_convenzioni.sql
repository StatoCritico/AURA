-- AURA - Archivi > Monitor convenzioni (29/11/2026, common/archivi/monitor.py).
-- Pagine web sorvegliate (listini, convenzioni, indici mensili): ogni notte il worker ne confronta
-- il testo con quello del controllo precedente e, se e' cambiato, avvisa via email i destinatari.
-- Tabella nuova: si puo' rilanciare.
CREATE TABLE IF NOT EXISTS monitor_pagine (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    titolo            VARCHAR(200) NOT NULL,
    url               VARCHAR(1000) NOT NULL,
    filtro            VARCHAR(200),                  -- confronta solo dal testo indicato in poi
    destinatari       TEXT,                          -- email separate da virgola
    note              TEXT,
    attiva            BOOLEAN NOT NULL DEFAULT TRUE,
    da_controllare    BOOLEAN NOT NULL DEFAULT TRUE,  -- nuova o "Controlla ora"
    impronta          CHAR(64),                      -- SHA-256 del testo confrontato
    testo             MEDIUMTEXT,
    ultimo_controllo  TIMESTAMP NULL,
    ultima_modifica   TIMESTAMP NULL,
    ultimo_esito      VARCHAR(20),                   -- PRIMA, INVARIATA, CAMBIATA, ERRORE
    ultimo_errore     TEXT,
    differenze        TEXT,                          -- righe cambiate dell'ultima modifica
    modifiche         INT NOT NULL DEFAULT 0,
    creata_da         CHAR(36),
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY ix_monitor_ente (ente_id),
    CONSTRAINT fk_monitor_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;
