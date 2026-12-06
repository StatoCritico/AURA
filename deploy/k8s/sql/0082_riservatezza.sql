-- AURA - Riservatezza (06/12/2026, progettazione/aura_riservatezza.md, common/riservatezza).
-- Modalita' del controllo delle uscite verso l'esterno scelta da ogni ente (Amministrazione ->
-- Riservatezza, solo ADMIN): senza riga vale RISERVATEZZA_MODALITA (predefinita: bilanciata).
-- Tabella nuova: si puo' rilanciare.
CREATE TABLE IF NOT EXISTS riservatezza_enti (
    ente_id        CHAR(36) PRIMARY KEY,
    modalita       VARCHAR(20) NOT NULL,             -- rigida, bilanciata, aperta
    modificata_da  VARCHAR(255),
    updated_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_riservatezza_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;
