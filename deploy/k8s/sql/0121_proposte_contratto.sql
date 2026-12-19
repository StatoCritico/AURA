-- AURA - Contratti: modulo RUP («Nuovi affidamenti», 20/12/2026; ripresa della 0099 del ramo
-- aura/contratti-proposte del 10/12/2026, mai eseguita) e presa in carico degli amministrativi.
--
-- I contratti nascono dai RUP: ogni RUP compila uno o piu' moduli (stato bozza: anche incompleti, in
-- parallelo), li salva quando vuole e preme «Invia»; se il modulo e' completo per la natura della
-- prestazione (lavori, servizi, servizi intellettuali, fornitura, fornitura con posa) passa agli
-- amministrativi (inviata, avviso per e-mail al gruppo Amministrativi), che lo prendono in carico o lo
-- assegnano a un collega (presa_in_carico), confermano o correggono il titolo (oggetto esteso), impostano
-- CPV e CCNL, lo respingono al RUP (respinta, con il motivo) o creano il contratto (creata): riga in
-- `contratti`, cartella sul server con le dichiarazioni di conflitto di interessi di RUP e DEC/DL e i
-- preventivi allegati (fase 01_Istruttoria). Regole in common/contratti/proposte.py.
--
-- Tabelle:
--   proposte_contratto  il modulo (una riga per affidamento);
--   proposte_allegati   preventivi e altri file allegati dal RUP (PDF o immagini), conservati
--                       nell'archivio dell'app finche' il contratto non esiste, poi spostati nella sua
--                       cartella (`spostato_in`).
-- users.sigla_contratti: sigla dell'operatore interno per il codice e la cartella dei contratti assegnati.
--
-- Permessi predefiniti (common/gruppi.py, PREDEFINITI_SCHEDE), solo dove la riga manca:
--   contratti.proposte        scheda «Nuovi affidamenti»: RUP usa, Amministrativi usa, Admin usa, altri inattivo;
--   contratti.presa_in_carico «Presa in carico» (permesso senza scheda propria: la sezione degli
--                             amministrativi della stessa pagina): Amministrativi usa, Admin usa, altri inattivo.
-- Le scelte fatte in Amministrazione -> Gruppi restano; l'API crea da sola le righe mancanti.
-- Tabelle e colonna nuove: si puo' rilanciare.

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

-- Set di caratteri e collazione del database, come 0001_schema.sql: le chiavi esterne puntano a enti e
-- users, che hanno quelli del database (le tabelle dei dati dell'ufficio tecnico sono invece in
-- utf8mb4_unicode_ci, ma qui nessuna query le confronta in SQL).
CREATE TABLE IF NOT EXISTS proposte_contratto (
    id                       CHAR(36) PRIMARY KEY,
    ente_id                  CHAR(36) NOT NULL,
    rup_utente_id            CHAR(36) NULL,               -- users.id del RUP che ha scritto il modulo
    rup_email                VARCHAR(255) NULL,
    stato                    VARCHAR(20) NOT NULL DEFAULT 'bozza',  -- bozza, inviata, presa_in_carico, respinta, creata
    procedura                VARCHAR(40) NULL DEFAULT 'affidamento_diretto',  -- per ora solo affidamenti diretti
    tipo_contratto_id        BIGINT UNSIGNED NULL,        -- tipi_contratto.id (AD alla creazione)
    anno                     SMALLINT NULL,
    categoria                CHAR(1) NULL,                -- lettera del codice AAXNN (CATEGORIE_CONTRATTO)
    natura                   VARCHAR(30) NULL,            -- lavori, servizi, servizi_intellettuali, fornitura, fornitura_posa
    -- persone
    dec_nome                 VARCHAR(150) NULL,           -- DEC (servizi e forniture) o DL (lavori)
    dec_email                VARCHAR(255) NULL,
    cse_nome                 VARCHAR(150) NULL,           -- solo lavori
    cse_email                VARCHAR(255) NULL,
    -- lavori
    soa_categorie            JSON NULL,                   -- categorie OG/OS (una o piu': OG1, OS28, OS12-A...)
    tipo_intervento          VARCHAR(40) NULL,            -- costruzione, demolizione, ristrutturazione, restauro, manutenzione_*
    -- oggetto
    oggetto_rup              TEXT NULL,
    oggetto_esteso           TEXT NULL,                   -- titolo confermato dall'amministrativo
    oggetto_compatto         VARCHAR(25) NULL,            -- generato dall'oggetto esteso (nome della cartella)
    oggetto_confermato_il    DATETIME NULL,
    motivazione              TEXT NULL,
    cup                      JSON NULL,                   -- elenco dei codici CUP (il primo e' il principale)
    cpv                      VARCHAR(12) NULL,            -- codice CPV principale (es. 45331000-6)
    cpv_secondari            JSON NULL,
    finanziamento            VARCHAR(40) NULL,            -- stato, regione, aziendale (anche piu' d'uno, con virgole)
    finanziamento_dettaglio  VARCHAR(255) NULL,
    -- opzione
    opzione                  TINYINT(1) NULL,
    importo_opzioni          DECIMAL(14,2) NULL,
    data_opzione             DATE NULL,
    -- sicurezza e importi
    sicurezza                VARCHAR(40) NULL,
    importo_base             DECIMAL(14,2) NULL,          -- base d'asta (ribassabile, oneri esclusi)
    oneri_sicurezza          DECIMAL(14,2) NULL,          -- non ribassabili (esclusi per i servizi intellettuali)
    sconto_tipo              VARCHAR(12) NULL,            -- euro, percentuale
    sconto_euro              DECIMAL(14,2) NULL,
    sconto_percentuale       DECIMAL(7,4) NULL,
    valore_complessivo       DECIMAL(14,2) NULL,          -- calcolato: base + oneri + opzione
    importo_contrattuale     DECIMAL(14,2) NULL,          -- calcolato: base - sconto + oneri
    manodopera_tipo          VARCHAR(12) NULL,            -- euro, percentuale
    manodopera_euro          DECIMAL(14,2) NULL,
    manodopera_percentuale   DECIMAL(7,4) NULL,
    iva_percentuale          DECIMAL(5,2) NULL,           -- solo lavori
    piu_preventivi           TINYINT(1) NULL,
    numero_preventivi        SMALLINT NULL,
    ccnl                     VARCHAR(255) NULL,           -- codice CNEL (es. F012) o NA, scelto dall'attivatore
    data_completamento       DATE NULL,
    -- operatore economico e dichiarazioni del RUP
    operatore_id             BIGINT UNSIGNED NULL,        -- operatori.id, se scelto dall'anagrafica
    operatore_nome           VARCHAR(255) NULL,
    operatore_piva           VARCHAR(16) NULL,
    operatore_cf             VARCHAR(16) NULL,
    importo_preventivo       DECIMAL(14,2) NULL,
    dichiara_esperienze      TINYINT(1) NULL,
    dichiara_congruita       TINYINT(1) NULL,
    controllo_importi        JSON NULL,                   -- esito dell'ultimo controllo assistito modulo <-> preventivo
    note_rup                 TEXT NULL,
    -- presa in carico
    note_amministrativo      TEXT NULL,
    motivo_respinta          TEXT NULL,
    inviata_il               DATETIME NULL,
    presa_da                 CHAR(36) NULL,               -- users.id dell'amministrativo
    assegnatario_id          CHAR(36) NULL,               -- users.id dell'amministrativo a cui e' assegnato il contratto
    presa_il                 DATETIME NULL,
    contratto_id             BIGINT UNSIGNED NULL,        -- contratti.id creato dalla proposta
    creata_il                DATETIME NULL,
    cartella                 VARCHAR(400) NULL,
    documenti                JSON NULL,                   -- percorsi dei documenti scritti nella cartella
    created_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY ix_proposte_ente_stato (ente_id, stato),
    KEY ix_proposte_rup (ente_id, rup_utente_id),
    CONSTRAINT fk_proposte_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_proposte_rup FOREIGN KEY (rup_utente_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_proposte_presa_da FOREIGN KEY (presa_da) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_proposte_assegnatario FOREIGN KEY (assegnatario_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS proposte_allegati (
    id                       CHAR(36) PRIMARY KEY,
    ente_id                  CHAR(36) NOT NULL,
    proposta_id              CHAR(36) NOT NULL,
    tipo                     VARCHAR(20) NOT NULL DEFAULT 'preventivo',  -- preventivo, altro_preventivo, altro
    nome_file                VARCHAR(255) NOT NULL,       -- nome originale
    mime                     VARCHAR(100) NULL,
    percorso                 VARCHAR(400) NULL,           -- relativo all'archivio dell'app (ARCHIVIO_DIR); NULL dopo lo spostamento
    sha256                   CHAR(64) NULL,
    dimensione               BIGINT NULL,
    testo                    MEDIUMTEXT NULL,             -- testo estratto (PDF) per il controllo degli importi e il CPV
    spostato_in              VARCHAR(400) NULL,           -- percorso nella cartella del contratto (relativo a CONTRATTI)
    caricato_da              CHAR(36) NULL,
    created_at               TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    KEY ix_allegati_proposta (proposta_id),
    CONSTRAINT fk_allegati_ente FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE,
    CONSTRAINT fk_allegati_proposta FOREIGN KEY (proposta_id) REFERENCES proposte_contratto(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Sigla dell'operatore interno (2-4 lettere maiuscole) dell'utente AURA, usata nel codice e nella
-- cartella dei contratti di cui e' assegnatario (decisione dell'utente del 10/12, ore 23:57)
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'sigla_contratti');
SET @sql := IF(@manca, 'ALTER TABLE users ADD COLUMN sigla_contratti VARCHAR(4) NULL, ADD UNIQUE KEY uq_users_sigla_contratti (sigla_contratti)', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

-- Permessi predefiniti delle due voci, solo dove la riga manca
INSERT IGNORE INTO gruppo_voci (gruppo_id, voce, permesso)
SELECT g.id, v.voce,
       CASE
         WHEN g.codice = 'ADMIN' THEN 'usa'
         WHEN v.voce = 'contratti.proposte' AND g.codice IN ('RUP', 'AMMINISTRATIVI') THEN 'usa'
         WHEN v.voce = 'contratti.presa_in_carico' AND g.codice = 'AMMINISTRATIVI' THEN 'usa'
         ELSE 'inattivo'
       END
FROM gruppi g
CROSS JOIN (SELECT 'contratti.proposte' AS voce UNION ALL SELECT 'contratti.presa_in_carico') v;

-- Verifica: tabelle, colonna e permessi delle due voci per gruppo
SELECT (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
         AND TABLE_NAME IN ('proposte_contratto', 'proposte_allegati')) AS tabelle_nuove,
       (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE()
         AND TABLE_NAME = 'users' AND COLUMN_NAME = 'sigla_contratti') AS sigla_contratti;
SELECT g.codice, gv.voce, gv.permesso FROM gruppi g JOIN gruppo_voci gv ON gv.gruppo_id = g.id
WHERE gv.voce IN ('contratti.proposte', 'contratti.presa_in_carico') ORDER BY g.ordine, g.codice, gv.voce;
