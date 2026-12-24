-- AURA – Contabilità (23/12/2026, migrazione 0172): fatture passive e quadro economico dei contratti.
--
-- fatture               una riga per documento (un file può contenerne più d'uno); gli importi di una nota di credito
--                       restano positivi, il segno è in `segno`;
-- fatture_righe         righe di dettaglio;
-- fatture_quote         parte di una fattura imputata a un contratto (o OdL), a un certificato, a una voce del quadro;
-- fatture_pagamenti     mandati;
-- fatture_impostazioni  giorni di pagamento e tolleranza delle quadrature dell'ente;
-- quadri_economici      versioni del quadro (iniziale, affidamento, varianti, assestato), una sola vigente per contratto;
-- quadri_voci           voci di ogni versione; importo vuoto = da compilare.
-- `contratto_id` = contratti.id e `ordine_id` = ordini_lavoro.id, senza chiave esterna come in bozze e proposte.
-- Modello: common/contabilita/modelli.py. Tabelle nuove, nessun dato esistente cambia: si può rilanciare.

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

-- Set di caratteri e collazione del database (come 0121): la chiave esterna punta a enti.
CREATE TABLE IF NOT EXISTS fatture (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    chiave              VARCHAR(190) NOT NULL,           -- partita IVA|numero|data[|TD04]; eliminate: + |id
    origine             VARCHAR(10) NOT NULL DEFAULT 'xml',  -- xml, p7m, pdf, nfs, manuale
    tipo_documento      VARCHAR(4) NULL,
    segno               SMALLINT NOT NULL DEFAULT 1,     -- -1 per le note di credito
    numero              VARCHAR(60) NOT NULL,
    data                DATE NULL,
    fornitore           VARCHAR(255) NULL,
    fornitore_piva      VARCHAR(28) NULL,
    fornitore_cf        VARCHAR(16) NULL,
    operatore_id        BIGINT NULL,                     -- operatori.id
    causale             TEXT NULL,
    cig                 JSON NULL,
    cup                 JSON NULL,
    imponibile          DECIMAL(16,2) NULL,
    iva                 DECIMAL(16,2) NULL,
    totale              DECIMAL(16,2) NULL,
    cassa               DECIMAL(16,2) NULL,
    ritenuta            DECIMAL(16,2) NULL,
    bollo               DECIMAL(16,2) NULL,
    split_payment       TINYINT(1) NULL,
    netto_a_pagare      DECIMAL(16,2) NULL,
    riepiloghi          JSON NULL,
    dati                JSON NULL,
    stato               VARCHAR(12) NOT NULL DEFAULT 'ricevuta',  -- ricevuta, verificata, contestata, rifiutata, liquidata, pagata
    data_ricezione      DATE NULL,
    data_scadenza       DATE NULL,
    identificativo_sdi  VARCHAR(40) NULL,
    riferimento_esterno VARCHAR(100) NULL,               -- id nel gestionale contabile
    nome_file           VARCHAR(255) NULL,
    percorso            VARCHAR(400) NULL,               -- relativo all'archivio dell'app
    percorso_pdf        VARCHAR(400) NULL,
    sha256              VARCHAR(64) NULL,
    avvisi              JSON NULL,
    da_confermare       TINYINT(1) NOT NULL DEFAULT 0,   -- letta da un PDF e non ancora confermata
    note                TEXT NULL,
    creato_da           VARCHAR(150) NULL,
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    eliminato_il        DATETIME NULL,
    UNIQUE KEY uq_fatture_chiave (ente_id, chiave),
    KEY ix_fatture_data (data),
    KEY ix_fatture_fornitore_piva (fornitore_piva),
    CONSTRAINT fk_fatture_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Fatture passive dei contratti. [AURA 0172]';

CREATE TABLE IF NOT EXISTS fatture_righe (
    id                  BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    fattura_id          VARCHAR(36) NOT NULL,
    numero              INT NULL,
    descrizione         LONGTEXT NULL,
    quantita            DECIMAL(18,5) NULL,
    um                  VARCHAR(20) NULL,
    prezzo              DECIMAL(18,5) NULL,
    totale              DECIMAL(18,5) NULL,
    aliquota            DECIMAL(5,2) NULL,
    natura              VARCHAR(5) NULL,
    KEY ix_fatture_righe_fattura_id (fattura_id),
    CONSTRAINT fk_fatture_righe_fattura FOREIGN KEY (fattura_id) REFERENCES fatture (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Righe delle fatture. [AURA 0172]';

CREATE TABLE IF NOT EXISTS fatture_quote (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    fattura_id          VARCHAR(36) NOT NULL,
    contratto_id        BIGINT NOT NULL,
    ordine_id           VARCHAR(36) NULL,
    certificato_id      VARCHAR(36) NULL,                -- contab_certificati.id
    voce_quadro         VARCHAR(20) NULL,                -- quadri_voci.codice
    imponibile          DECIMAL(16,2) NOT NULL,
    iva                 DECIMAL(16,2) NULL,
    proposta            TINYINT(1) NOT NULL DEFAULT 0,   -- abbinata da AURA, da confermare
    creato_da           VARCHAR(150) NULL,
    KEY ix_fatture_quote_fattura_id (fattura_id),
    KEY ix_fatture_quote_contratto_id (contratto_id),
    CONSTRAINT fk_fatture_quote_fattura FOREIGN KEY (fattura_id) REFERENCES fatture (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Quote delle fatture per contratto, certificato e voce del quadro. [AURA 0172]';

CREATE TABLE IF NOT EXISTS fatture_pagamenti (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    fattura_id          VARCHAR(36) NOT NULL,
    data                DATE NULL,
    importo             DECIMAL(16,2) NOT NULL,
    riferimento         VARCHAR(60) NULL,                -- numero del mandato
    origine             VARCHAR(10) NOT NULL DEFAULT 'manuale',  -- manuale, nfs
    UNIQUE KEY uq_fatture_pagamenti (fattura_id, riferimento),
    KEY ix_fatture_pagamenti_fattura_id (fattura_id),
    CONSTRAINT fk_fatture_pagamenti_fattura FOREIGN KEY (fattura_id) REFERENCES fatture (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Pagamenti delle fatture (mandati). [AURA 0172]';

CREATE TABLE IF NOT EXISTS fatture_impostazioni (
    ente_id             CHAR(36) NOT NULL PRIMARY KEY,
    giorni_pagamento    SMALLINT NOT NULL DEFAULT 60,    -- dalla data della fattura
    fine_mese           TINYINT(1) NOT NULL DEFAULT 1,   -- la scadenza va all'ultimo del mese
    scadenza_dal_file   TINYINT(1) NOT NULL DEFAULT 0,   -- vale prima la scadenza scritta dal fornitore
    tolleranza          DECIMAL(16,2) NOT NULL DEFAULT 1.00,
    partita_iva         VARCHAR(11) NULL,                -- dell'ente
    updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    aggiornato_da       VARCHAR(150) NULL,
    CONSTRAINT fk_fatture_impostazioni_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Termini di pagamento e tolleranza delle quadrature. [AURA 0172]';

CREATE TABLE IF NOT EXISTS quadri_economici (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    ente_id             CHAR(36) NOT NULL,
    contratto_id        BIGINT NOT NULL,
    versione            SMALLINT NOT NULL DEFAULT 1,
    nome                VARCHAR(150) NOT NULL,
    tipo                VARCHAR(20) NOT NULL DEFAULT 'lavori',       -- lavori, servizi_forniture
    fase                VARCHAR(12) NOT NULL DEFAULT 'affidamento',  -- iniziale, affidamento, variante, assestato
    data                DATE NULL,
    atto                VARCHAR(255) NULL,
    importo_atto        DECIMAL(16,2) NULL,              -- totale scritto nell'atto, IVA compresa
    vigente             TINYINT(1) NOT NULL DEFAULT 1,
    note                TEXT NULL,
    creato_da           VARCHAR(150) NULL,
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    eliminato_il        DATETIME NULL,
    KEY ix_quadri_economici_contratto_id (contratto_id),
    CONSTRAINT fk_quadri_economici_ente FOREIGN KEY (ente_id) REFERENCES enti (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Versioni del quadro economico dei contratti. [AURA 0172]';

CREATE TABLE IF NOT EXISTS quadri_voci (
    id                  VARCHAR(36) NOT NULL PRIMARY KEY,
    quadro_id           VARCHAR(36) NOT NULL,
    codice              VARCHAR(20) NOT NULL,
    sezione             VARCHAR(1) NOT NULL DEFAULT 'A',
    descrizione         VARCHAR(255) NOT NULL,
    importo             DECIMAL(16,2) NULL,              -- IVA esclusa; vuoto = da compilare
    aliquota_iva        DECIMAL(5,2) NULL,
    contrattuale        TINYINT(1) NOT NULL DEFAULT 0,
    fonte               VARCHAR(150) NULL,
    ordine              SMALLINT NOT NULL DEFAULT 0,
    UNIQUE KEY uq_quadri_voci (quadro_id, codice),
    CONSTRAINT fk_quadri_voci_quadro FOREIGN KEY (quadro_id) REFERENCES quadri_economici (id) ON DELETE CASCADE
) ENGINE=InnoDB COMMENT='Voci del quadro economico. [AURA 0172]';

-- Verifica
SELECT COUNT(*) AS tabelle, IF(COUNT(*) = 7, 'OK', 'MANCANO TABELLE') AS esito
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN ('fatture', 'fatture_righe', 'fatture_quote', 'fatture_pagamenti', 'fatture_impostazioni',
                     'quadri_economici', 'quadri_voci');
