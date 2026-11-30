-- AURA - Archivi > Popola da banche dati (30/11/2026, common/archivi/popola.py): righe scaricate
-- dal worker dalle banche dati pubbliche (elenco dei comuni ISTAT, particelle di Zornade, CIG e
-- aggiudicatari della BDNCP di ANAC) prima del confronto con le tabelle di NocoBase. Tabella di
-- appoggio come mef_immobili: ogni scaricamento della stessa tipologia sostituisce le righe
-- dell'ente. Nessun dato di NocoBase qui. Tabella nuova: si puo' rilanciare.
CREATE TABLE IF NOT EXISTS popola_dati (
    id            BIGINT AUTO_INCREMENT PRIMARY KEY,
    ente_id       CHAR(36) NOT NULL,
    tipologia     VARCHAR(20) NOT NULL,           -- COMUNI, CATASTO, CONTRATTI, OPERATORI
    chiave        VARCHAR(120) NOT NULL,          -- codice ISTAT, comune|foglio|particella, CIG, CF/P.IVA
    dati          JSON NOT NULL,
    fonte         VARCHAR(500),
    lavoro_id     CHAR(36),
    scaricato_il  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_popola_dati_chiave (ente_id, tipologia, chiave),
    KEY ix_popola_dati_tipologia (ente_id, tipologia),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

SHOW TABLES LIKE 'popola_dati';
