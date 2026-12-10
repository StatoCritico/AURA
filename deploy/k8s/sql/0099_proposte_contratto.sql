-- AURA - Contratti: proposte di contratto dei RUP («modulo RUP») e presa in carico degli
-- amministrativi (10/12/2026, progettazione/aura_contratti.md, «CIG, CUP e proposte dei RUP»).
--
-- I contratti nascono dai RUP: ogni RUP compila uno o piu' moduli (stato bozza), li salva quando
-- vuole e preme «Crea»; se i campi obbligatori ci sono il modulo passa agli amministrativi
-- (inviata, avviso per e-mail), che lo prendono in carico (presa_in_carico), validano o modificano
-- l'oggetto, lo respingono al RUP (respinta, con il motivo) o creano il contratto (creata): riga in
-- `contratti`, cartella sul server e moduli RUP e DEC (common/contratti/proposte.py).
--
-- Permessi predefiniti delle due schede nuove della matrice dei Gruppi (common/gruppi.py):
--   contratti.proposte        «Proposte RUP»:    RUP usa, Amministrativi mostra, Admin usa, altri inattivo;
--   contratti.presa_in_carico «Presa in carico»: Amministrativi usa, Admin usa, altri inattivo.
-- Le righe si aggiungono solo se mancano (le scelte fatte in Amministrazione -> Gruppi restano);
-- l'API crea da sola le righe mancanti con gli stessi permessi (assicura_gruppi).
-- Tabella nuova: si puo' rilanciare.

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

CREATE TABLE IF NOT EXISTS proposte_contratto (
    id                       CHAR(36) PRIMARY KEY,
    ente_id                  CHAR(36) NOT NULL,
    rup_utente_id            CHAR(36) NULL,               -- users.id del RUP che ha scritto il modulo
    rup_email                VARCHAR(255) NULL,
    stato                    VARCHAR(20) NOT NULL DEFAULT 'bozza',  -- bozza, inviata, presa_in_carico, respinta, creata
    categoria                CHAR(1) NULL,                -- lettera del codice AAXNN (CATEGORIE_CONTRATTO)
    tipo_contratto_id        BIGINT UNSIGNED NULL,        -- tipi_contratto.id
    padre_id                 BIGINT UNSIGNED NULL,        -- contratti.id dell'accordo quadro (contratti applicativi)
    anno                     SMALLINT NULL,
    oggetto_rup              TEXT NULL,
    oggetto_esteso           TEXT NULL,
    oggetto_compatto         VARCHAR(25) NULL,
    motivazione              TEXT NULL,                   -- esigenza
    importo_stimato          DECIMAL(14,2) NULL,
    importo_opzioni          DECIMAL(14,2) NULL,
    procedura                VARCHAR(40) NULL,
    finanziamento            VARCHAR(40) NULL,
    finanziamento_dettaglio  VARCHAR(255) NULL,
    cup                      VARCHAR(15) NULL,
    cui                      VARCHAR(21) NULL,
    ambito                   VARCHAR(20) NULL,
    sedi                     JSON NULL,                   -- id delle sedi
    dec_nome                 VARCHAR(150) NULL,
    dec_email                VARCHAR(255) NULL,
    durata_giorni            INT NULL,
    data_avvio_prevista      DATE NULL,
    operatore_proposto       VARCHAR(255) NULL,
    note_rup                 TEXT NULL,
    note_amministrativo      TEXT NULL,
    motivo_respinta          TEXT NULL,
    inviata_il               DATETIME NULL,
    presa_da                 CHAR(36) NULL,               -- users.id dell'amministrativo
    presa_il                 DATETIME NULL,
    contratto_id             BIGINT UNSIGNED NULL,        -- contratti.id creato dalla proposta
    creata_il                DATETIME NULL,
    cartella                 VARCHAR(400) NULL,
    documenti                JSON NULL,                   -- percorsi dei moduli creati
    created_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_proposte_ente_stato (ente_id, stato),
    KEY ix_proposte_rup (ente_id, rup_utente_id),
    CONSTRAINT fk_proposte_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_proposte_rup FOREIGN KEY (rup_utente_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_proposte_presa_da FOREIGN KEY (presa_da) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;  -- set di caratteri del database, come 0001_schema.sql (chiavi esterne su enti e users)

-- Permessi predefiniti delle due schede nuove, solo dove la riga manca
INSERT IGNORE INTO gruppo_voci (gruppo_id, voce, permesso)
SELECT g.id, v.voce,
       CASE
         WHEN g.codice = 'ADMIN' THEN 'usa'
         WHEN v.voce = 'contratti.proposte' AND g.codice = 'RUP' THEN 'usa'
         WHEN v.voce = 'contratti.proposte' AND g.codice = 'AMMINISTRATIVI' THEN 'mostra'
         WHEN v.voce = 'contratti.presa_in_carico' AND g.codice = 'AMMINISTRATIVI' THEN 'usa'
         ELSE 'inattivo'
       END
FROM gruppi g
CROSS JOIN (SELECT 'contratti.proposte' AS voce UNION ALL SELECT 'contratti.presa_in_carico') v;

-- Verifica: permessi delle due schede per gruppo
SELECT g.codice, gv.voce, gv.permesso FROM gruppi g JOIN gruppo_voci gv ON gv.gruppo_id = g.id
WHERE gv.voce IN ('contratti.proposte', 'contratti.presa_in_carico') ORDER BY g.ordine, g.codice, gv.voce;
