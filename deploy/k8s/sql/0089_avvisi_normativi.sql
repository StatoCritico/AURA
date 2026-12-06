-- AURA - Monitoraggio normativo, avvisi a chi usa la norma (06/12/2026, common/monitoraggio/avvisi.py,
-- progettazione/aura_monitoraggio.md). Quando normattiva-sync salva un nuovo testo di un articolo ne
-- registra il testo precedente e quello nuovo (norme_modifiche); a fine giro avvisa, una volta per
-- persona, l'autore delle bozze che citano l'articolo e il RUP del contratto (email con la coda
-- notifiche_email e avviso nella Home). Preferenza per utente "ricevi avvisi normativi" (senza riga:
-- si'). Tabelle nuove: si puo' rilanciare.
CREATE TABLE IF NOT EXISTS norme_modifiche (
    id                  BIGINT AUTO_INCREMENT PRIMARY KEY,
    urn_atto            VARCHAR(255) NOT NULL,
    articolo            VARCHAR(30) NOT NULL,
    rubrica             TEXT,
    vigenza_inizio      DATE,                       -- da quando vale il nuovo testo
    vigenza_precedente  DATE,                       -- inizio del testo sostituito
    testo_prima         MEDIUMTEXT,
    testo_dopo          MEDIUMTEXT,
    rilevata_il         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    avvisata_il         TIMESTAMP NULL,             -- vuota: avvisi ancora da mandare
    KEY ix_norme_modifiche_articolo (urn_atto, articolo),
    KEY ix_norme_modifiche_avvisata (avvisata_il)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS avvisi_normativi (
    id          CHAR(36) PRIMARY KEY,
    ente_id     CHAR(36) NOT NULL,
    user_id     CHAR(36),                           -- vuoto: solo indirizzo (es. RUP senza utente AURA)
    email       VARCHAR(255),
    tipo        VARCHAR(20) NOT NULL DEFAULT 'NORMA',  -- NORMA, TEMI
    oggetto     VARCHAR(255) NOT NULL,
    testo       MEDIUMTEXT NOT NULL,
    dati_json   JSON,
    letto_il    TIMESTAMP NULL,
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY ix_avvisi_normativi_utente (user_id, letto_il),
    KEY ix_avvisi_normativi_ente (ente_id, created_at),
    CONSTRAINT fk_avvisi_normativi_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_avvisi_normativi_utente FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS monitoraggio_preferenze (
    user_id           CHAR(36) PRIMARY KEY,
    avvisi_normativi  BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_monitoraggio_preferenze_utente FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

SHOW TABLES LIKE 'norme_modifiche';
