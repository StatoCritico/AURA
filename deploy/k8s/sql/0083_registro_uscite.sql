-- AURA - Registro delle uscite verso destinazioni esterne (06/12/2026, relazione rev. 2 C8,
-- common/riservatezza/uscite.py). Una riga per ogni invio a una destinazione esterna (modello
-- esterno, server MCP esterni, altri servizi), per ogni blocco e per ogni richiesta di conferma.
-- MAI il contenuto: solo le categorie dei dati rilevati, l'esito e il motivo. Il worker cancella
-- le righe piu' vecchie di RISERVATEZZA_CONSERVAZIONE_MESI (predefinito 12).
-- Tabella nuova: si puo' rilanciare.
CREATE TABLE IF NOT EXISTS riservatezza_uscite (
    id            BIGINT AUTO_INCREMENT PRIMARY KEY,
    created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    ente_id       CHAR(36),                          -- vuoto: lavoro senza ente
    utente        VARCHAR(255),                      -- username; vuoto nei lavori del worker
    tipo          VARCHAR(20) NOT NULL,              -- LLM, MCP, HTTP
    destinazione  VARCHAR(300) NOT NULL,             -- nome e host, mai percorso e parametri
    contesto      VARCHAR(100),                      -- verifica, assistente, ricerca, catasto...
    livello       VARCHAR(20),                       -- PUBBLICO, INTERNO, RISERVATO
    modalita      VARCHAR(20) NOT NULL,              -- rigida, bilanciata, aperta
    categorie     JSON,                              -- es. ["CODICE_FISCALE", "EMAIL"]
    esito         VARCHAR(20) NOT NULL,              -- consenti, chiedi, blocca, confermato
    motivo        VARCHAR(500),
    KEY ix_riservatezza_uscite_ente_data (ente_id, created_at),
    KEY ix_riservatezza_uscite_data (created_at)
) ENGINE=InnoDB;
