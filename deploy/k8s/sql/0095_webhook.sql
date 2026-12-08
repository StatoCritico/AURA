-- AURA - Archivi > Webhook (08/12/2026, progettazione/aura_bitrix.md).
-- Webhook in uscita configurati dall'amministratore (per ora un tipo: Bitrix24). L'anagrafica dei
-- RUP autorevole e' in AURA: AURA alimenta Bitrix24 (campo RUP degli elementi dei contratti), mai
-- il contrario. L'indirizzo del webhook in ingresso di Bitrix24 contiene il codice segreto: si
-- salva CIFRATO con CHIAVE_CIFRATURA (common/cifratura.py); `url_mascherato` e' la sola forma che
-- l'API mostra (portale e utente, codice nascosto). `mappatura`: entita' dei contratti
-- (predefinita 1044), campi del RUP da scrivere (predefiniti ufCrm13Rup e assignedById), dominio
-- obbligatorio delle e-mail: le stesse regole delle copie notturne, che restano lo scrittore
-- notturno (qui solo invio immediato e anteprima/applica manuali; nessun giro notturno).
-- `utenti_noti`: e-mail -> ID utente Bitrix24 trovati nei giri confermati (i giri automatici li riusano senza
-- inviare le e-mail).
-- webhook_giri: registro dei giri (anteprima o applica, manuali o dopo un cambio dei RUP) con
-- conteggi ed errori sintetici; fa anche da lavoro per il worker (coda archivi).
-- Tabelle nuove: si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS webhook (
    id                CHAR(36) PRIMARY KEY,
    ente_id           CHAR(36) NOT NULL,
    tipo              VARCHAR(30) NOT NULL DEFAULT 'BITRIX24',
    nome              VARCHAR(200) NOT NULL,
    url_cifrato       TEXT,                          -- https://<portale>/rest/<utente>/<codice>/ cifrato
    url_mascherato    VARCHAR(300),                  -- https://<portale>/rest/<utente>/••••/
    attivo            BOOLEAN NOT NULL DEFAULT FALSE,
    esterno           BOOLEAN NOT NULL DEFAULT TRUE, -- i dati inviati escono dall'ente (riservatezza)
    mappatura         JSON,
    automatica        BOOLEAN NOT NULL DEFAULT FALSE, -- invio immediato dopo un cambio dei RUP o del RUP di un contratto
    utenti_noti       JSON,
    ultima_prova      DATETIME NULL,
    ultimo_esito      VARCHAR(20),
    ultimo_messaggio  TEXT,
    prova             JSON,                          -- portale, utente del webhook, permessi, entita'
    creato_da         VARCHAR(100),
    modificato_da     VARCHAR(100),
    created_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_webhook_ente (ente_id),
    CONSTRAINT fk_webhook_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS webhook_giri (
    id               CHAR(36) PRIMARY KEY,
    webhook_id       CHAR(36) NOT NULL,
    ente_id          CHAR(36) NOT NULL,
    utente           VARCHAR(100),                   -- chi l'ha avviato (vuoto = automatico)
    modalita         VARCHAR(20) NOT NULL,           -- ANTEPRIMA, APPLICA
    origine          VARCHAR(20) NOT NULL,           -- manuale, rup, contratto
    stato            VARCHAR(20) NOT NULL DEFAULT 'IN_CODA',  -- IN_CODA, IN_CORSO, COMPLETATO, ERRORE
    conferma_uscita  BOOLEAN NOT NULL DEFAULT FALSE, -- una persona ha confermato l'invio delle e-mail
    richiesta        JSON,                           -- contratti o e-mail del giro (vuoto = tutti)
    conteggi         JSON,
    errori           JSON,                           -- errori sintetici (al piu' 50)
    dettaglio        JSON,                           -- righe dell'anteprima o del giro (al piu' 2000)
    messaggio        TEXT,
    avviato_il       DATETIME NULL,
    completato_il    DATETIME NULL,
    created_at       DATETIME NOT NULL,
    KEY ix_webhook_giri_webhook (webhook_id, created_at),
    KEY ix_webhook_giri_stato (stato, created_at),
    CONSTRAINT fk_webhook_giri_webhook FOREIGN KEY (webhook_id) REFERENCES webhook(id) ON DELETE CASCADE,
    CONSTRAINT fk_webhook_giri_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;
