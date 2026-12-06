-- AURA - Monitoraggio normativo, temi sorvegliati (06/12/2026, common/monitoraggio/temi.py,
-- progettazione/aura_monitoraggio.md). Un tema raccoglie articoli e atti collegati (URN) e parole
-- chiave per cercare atti nuovi su Normattiva; gli utenti si iscrivono. Il giro periodico del worker
-- (di predefinito ogni 7 giorni) registra le novita', le fa classificare dal modello linguistico
-- interno ("materiale" o no, correggibile dall'utente) e manda il riepilogo agli iscritti.
-- Nessun tema predefinito: gli esempi sono nella documentazione. Tabelle nuove: si puo' rilanciare.
CREATE TABLE IF NOT EXISTS temi_sorvegliati (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    nome              VARCHAR(200) NOT NULL,
    descrizione       TEXT,
    parole_chiave     TEXT,                          -- una ricerca per riga
    frequenza_giorni  INT NOT NULL DEFAULT 7,
    attivo            BOOLEAN NOT NULL DEFAULT TRUE,
    da_controllare    BOOLEAN NOT NULL DEFAULT FALSE, -- "Controlla ora"
    ultimo_giro       TIMESTAMP NULL,
    verificato_al     TIMESTAMP NULL,                -- fine del periodo controllato (fonte raggiunta)
    ultimo_esito      VARCHAR(30),                   -- OK, FONTE_NON_RAGGIUNTA, ERRORE
    ultimo_messaggio  TEXT,
    creato_da         CHAR(36),
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY ix_temi_sorvegliati_ente (ente_id),
    CONSTRAINT fk_temi_sorvegliati_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS temi_norme (
    id         CHAR(36) PRIMARY KEY,
    tema_id    CHAR(36) NOT NULL,
    urn_atto   VARCHAR(255) NOT NULL,
    articolo   VARCHAR(30),                          -- vuoto: l'atto intero
    citazione  VARCHAR(500),
    UNIQUE KEY uq_tema_norma (tema_id, urn_atto, articolo),
    KEY ix_temi_norme_urn (urn_atto, articolo),
    CONSTRAINT fk_temi_norme_tema FOREIGN KEY (tema_id) REFERENCES temi_sorvegliati(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS temi_iscritti (
    tema_id     CHAR(36) NOT NULL,
    user_id     CHAR(36) NOT NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (tema_id, user_id),
    CONSTRAINT fk_temi_iscritti_tema FOREIGN KEY (tema_id) REFERENCES temi_sorvegliati(id) ON DELETE CASCADE,
    CONSTRAINT fk_temi_iscritti_utente FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS temi_novita (
    id               CHAR(36) PRIMARY KEY,
    tema_id          CHAR(36) NOT NULL,
    tipo             VARCHAR(30) NOT NULL,           -- ARTICOLO_MODIFICATO, ATTO_AGGIORNATO, ATTO_NUOVO
    chiave           VARCHAR(255) NOT NULL,
    urn              VARCHAR(300),
    titolo           VARCHAR(500) NOT NULL,
    data             DATE,
    dettaglio        TEXT,
    materiale        BOOLEAN,                        -- vuoto: non classificata
    motivazione      TEXT,
    classificata_da  VARCHAR(20),                    -- LLM, UTENTE
    modello_llm      VARCHAR(100),
    corretta_da      CHAR(36),
    corretta_il      TIMESTAMP NULL,
    giro_il          TIMESTAMP NOT NULL,
    created_at       TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_tema_novita (tema_id, chiave),
    KEY ix_temi_novita_giro (tema_id, giro_il),
    CONSTRAINT fk_temi_novita_tema FOREIGN KEY (tema_id) REFERENCES temi_sorvegliati(id) ON DELETE CASCADE
) ENGINE=InnoDB;

SHOW TABLES LIKE 'temi_%';
