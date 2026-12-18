-- AURA - Assistente specialistico per argomenti (10/12/2026, progettazione/aura_specialistica.md,
-- common/specialistica/). L'Assistente (Atti -> Assistente) risponde da esperto di un argomento
-- (ambiente, edilizia, lavori pubblici, antincendio, energia, sicurezza, impianti) partendo dalle
-- fonti ufficiali vigenti dell'argomento: norme (testo vigente da Normattiva, EUR-Lex o dal sito
-- dell'ente che le pubblica) e documenti (sentenze, pareri, regole tecniche), indicizzati qui per
-- articolo e comma.
--
-- spec_argomenti      argomenti dell'ente, dal pacchetto (pacchetto/specialistica/argomenti.yaml);
--                     `impronta` = contenuto dell'elenco dell'argomento come importato (confronto
--                     con il pacchetto successivo)
-- spec_fonti          norme e documenti di ogni argomento: dal pacchetto, aggiunti a mano o trovati
--                     dal giro notturno (origine pacchetto | manuale | notturno; le notturne restano
--                     `confermata` = FALSE finche' l'amministratore non le conferma). Mai cancellate:
--                     `valido_al` (cancellazione logica, anche per le fonti tolte dal pacchetto).
--                     `urn_atto` collega le norme alla libreria normativa (norme_atti,
--                     norme_articoli_versioni) senza chiave esterna: l'atto entra in libreria al primo
--                     scaricamento.
-- spec_passaggi       indice locale per il recupero: un passaggio per comma (o per paragrafo dei
--                     documenti) con le radici delle parole per BM25 (`termini`) e, se c'e' il modello
--                     di embedding (EMBEDDING_BASE_URL), il vettore. Si ricostruisce dalle fonti.
-- spec_aggiornamenti  giri di aggiornamento (notturni o «Aggiorna ora»): inizio, fine, esito e
--                     dettagli per argomento e raccoglitore; fa anche da lavoro per il worker.
-- spec_impostazioni   per ente: indirizzo del server di distribuzione degli elenchi e ultimo
--                     controllo (versione disponibile, mai applicata da sola), motore di ricerca web
--                     con la chiave CIFRATA con CHIAVE_CIFRATURA (common/cifratura.py, mai restituita
--                     dall'API), domini preferiti, stato dei raccoglitori notturni.
--
-- Permessi: schede nuove di Archivi «Argomenti» (archivi.argomenti) e «Ricerca web»
-- (archivi.ricerca_web): Admin «Usa», gli altri gruppi «Inattivo» (come 0081); si scrivono una sola
-- volta (INSERT IGNORE: le scelte successive in Amministrazione -> Gruppi restano).
-- Tabelle nuove: si puo' rilanciare.

-- Sicurezza: va eseguito sul database di AURA, mai sul database `nocobase`.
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

CREATE TABLE IF NOT EXISTS spec_argomenti (
    id               CHAR(36) PRIMARY KEY,
    ente_id          CHAR(36) NOT NULL,
    codice           VARCHAR(40) NOT NULL,           -- ambiente, edilizia, lavori_pubblici...
    nome             VARCHAR(100) NOT NULL,
    descrizione      TEXT,
    ordine           INT NOT NULL DEFAULT 0,
    attivo           BOOLEAN NOT NULL DEFAULT TRUE,
    versione         VARCHAR(50),                    -- versione dell'elenco dell'argomento
    pacchetto        VARCHAR(200),                   -- pacchetto da cui viene (nome e versione)
    impronta         CHAR(64),                       -- contenuto dell'elenco come importato
    sorveglianza     JSON,                           -- fonti_aggiornamento dell'elenco: raccoglitori e parole chiave
    aggiornato_il    DATETIME NULL,                  -- ultimo aggiornamento di fonti o testi
    created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_spec_argomenti (ente_id, codice),
    CONSTRAINT fk_spec_argomenti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri e collazione del database, come 0095 e 0111 (chiave esterna su enti)

CREATE TABLE IF NOT EXISTS spec_fonti (
    id                   CHAR(36) PRIMARY KEY,
    ente_id              CHAR(36) NOT NULL,
    argomento_id         CHAR(36) NOT NULL,
    categoria            VARCHAR(20) NOT NULL,       -- norma, documento
    chiave               VARCHAR(120) NOT NULL,      -- unica nell'argomento (minuscole e trattini)
    tipo                 VARCHAR(40) NOT NULL,       -- decreto_legislativo, dm... / sentenza_corte_conti, parere_mit...
    estremi              VARCHAR(500) NOT NULL,
    titolo               TEXT,
    breve                VARCHAR(300),
    urn                  VARCHAR(255),               -- Normattiva (atti dello Stato)
    celex                VARCHAR(40),                -- EUR-Lex (atti UE)
    url                  VARCHAR(1000),              -- altre fonti; obbligatorio per i documenti
    fonte                VARCHAR(30),                -- normattiva, eurlex, regione_er, gu, vvf, mase, mit, gse...
    data                 VARCHAR(10),                -- documenti: data, anche solo anno o anno-mese
    stato                VARCHAR(20) NOT NULL DEFAULT 'vigente',  -- vigente, abrogato, da_verificare
    sostituito_da        VARCHAR(300),
    etichette            JSON,
    tecnodb              JSON,                       -- file di tecnodb da cui e' stata riconosciuta
    origine              VARCHAR(20) NOT NULL DEFAULT 'pacchetto', -- pacchetto, manuale, notturno
    confermata           BOOLEAN NOT NULL DEFAULT TRUE,  -- FALSE: trovata dal notturno, da verificare
    raccoglitore         VARCHAR(40),                -- notturno: raccoglitore che l'ha trovata
    urn_atto             VARCHAR(255),               -- collegamento a norme_atti (libreria normativa)
    impronta_pacchetto   CHAR(64),                   -- voce del pacchetto come importata
    impronta_testo       CHAR(64),                   -- testo indicizzato (passaggi)
    testo_aggiornato_il  DATETIME NULL,
    ultimo_controllo     DATETIME NULL,
    errore               TEXT,                       -- ultimo errore di scaricamento o indicizzazione
    dettagli             JSON,                       -- articoli indicizzati, stato su Normattiva...
    note                 TEXT,
    creato_da            VARCHAR(100),
    modificato_da        VARCHAR(100),
    valido_al            DATETIME NULL,              -- cancellazione logica
    created_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at           DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_spec_fonti (argomento_id, chiave),
    KEY ix_spec_fonti_ente (ente_id, stato),
    KEY ix_spec_fonti_urn (urn_atto),
    CONSTRAINT fk_spec_fonti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_spec_fonti_argomento FOREIGN KEY (argomento_id) REFERENCES spec_argomenti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri e collazione del database, come 0095 e 0111 (chiave esterna su enti)

CREATE TABLE IF NOT EXISTS spec_passaggi (
    id               BIGINT AUTO_INCREMENT PRIMARY KEY,
    fonte_id         CHAR(36) NOT NULL,
    argomento_id     CHAR(36) NOT NULL,
    ordine           INT NOT NULL,
    riferimento      VARCHAR(200),                   -- «art. 3, comma 1», «Allegato I», «paragrafo 4»
    testo            MEDIUMTEXT NOT NULL,
    termini          MEDIUMTEXT,                     -- radici delle parole (common/ricerca.py), per BM25
    impronta         CHAR(64) NOT NULL,
    vettore          LONGBLOB,                       -- embedding float32 normalizzato (facoltativo)
    modello_vettore  VARCHAR(200),
    created_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_spec_passaggi_argomento (argomento_id),
    KEY ix_spec_passaggi_fonte (fonte_id, ordine),
    CONSTRAINT fk_spec_passaggi_fonte FOREIGN KEY (fonte_id) REFERENCES spec_fonti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri e collazione del database, come 0095 e 0111 (chiave esterna su enti)

CREATE TABLE IF NOT EXISTS spec_aggiornamenti (
    id            CHAR(36) PRIMARY KEY,
    ente_id       CHAR(36) NOT NULL,
    origine       VARCHAR(20) NOT NULL,              -- notturno, manuale
    stato         VARCHAR(20) NOT NULL DEFAULT 'IN_CODA',  -- IN_CODA, IN_CORSO, COMPLETATO, ERRORE
    richiesto_da  VARCHAR(100),
    worker        VARCHAR(100),
    inizio        DATETIME NULL,
    fine          DATETIME NULL,
    esito         VARCHAR(20),                       -- OK, PARZIALE, ERRORE
    dettagli      JSON,                              -- per argomento e raccoglitore, server, errori
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_spec_aggiornamenti_ente (ente_id, created_at),
    KEY ix_spec_aggiornamenti_stato (stato, created_at),
    CONSTRAINT fk_spec_aggiornamenti_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri e collazione del database, come 0095 e 0111 (chiave esterna su enti)

CREATE TABLE IF NOT EXISTS spec_impostazioni (
    ente_id                      CHAR(36) PRIMARY KEY,
    server_url                   VARCHAR(500),       -- server di distribuzione degli elenchi
    server_ultimo_controllo      DATETIME NULL,
    server_versione_disponibile  VARCHAR(50),
    server_zip                   VARCHAR(1000),
    server_sha256                CHAR(64),
    server_note                  TEXT,
    server_errore                TEXT,
    versione_installata          VARCHAR(50),        -- versione degli elenchi importata
    ricerca_provider             VARCHAR(20) NOT NULL DEFAULT 'nessuno',  -- nessuno, brave, tavily, anthropic
    ricerca_chiave_cifrata       TEXT,               -- cifrata con CHIAVE_CIFRATURA
    ricerca_domini               JSON,               -- domini preferiti
    ricerca_max_risultati        INT NOT NULL DEFAULT 5,
    raccoglitori                 JSON,               -- stato dei raccoglitori notturni (ultimo parere visto...)
    modificato_da                VARCHAR(100),
    updated_at                   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_spec_impostazioni_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;  -- set di caratteri e collazione del database, come 0095 e 0111 (chiave esterna su enti)

-- Permessi predefiniti delle due schede nuove di Archivi (common/gruppi.py VOCI_MENU): Admin «Usa»,
-- gli altri «Inattivo». INSERT IGNORE: le righe gia' presenti (scelte dell'amministratore o create
-- dall'API) restano come sono.
INSERT IGNORE INTO gruppo_voci (gruppo_id, voce, permesso)
SELECT g.id, 'archivi.argomenti', IF(g.codice = 'ADMIN', 'usa', 'inattivo') FROM gruppi g;
INSERT IGNORE INTO gruppo_voci (gruppo_id, voce, permesso)
SELECT g.id, 'archivi.ricerca_web', IF(g.codice = 'ADMIN', 'usa', 'inattivo') FROM gruppi g;

SHOW TABLES LIKE 'spec_%';
