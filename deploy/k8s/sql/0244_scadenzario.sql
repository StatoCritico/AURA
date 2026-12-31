-- AURA – Scadenzario unico e soglie del cruscotto (31/12/2026, migrazione 0244; progettazione/aura_scadenzario.md, aura_cruscotto.md)
--
-- scadenzario_seguiti       cio' che le persone aggiungono a una scadenza: responsabile, sostituto, rinvio con il motivo. La scadenza resta
--                           nel suo modulo (fonte + chiave): qui non si copia nessun dato e la data di legge non cambia mai
-- scadenzario_libere        scadenze scritte a mano
-- scadenzario_impostazioni  e-mail unica del lunedi' e solleciti, spenti finche' un amministratore non li accende
-- cruscotto_impostazioni    soglie dei semafori (JSON), una riga per ente; senza riga valgono quelle del programma
-- Rieseguibile.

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

CREATE TABLE IF NOT EXISTS scadenzario_seguiti (
    id               CHAR(36) PRIMARY KEY,
    ente_id          CHAR(36) NOT NULL,
    fonte            VARCHAR(40) NOT NULL,              -- modulo: garanzie, affitti... oppure «libere»
    chiave           VARCHAR(190) NOT NULL,             -- della scadenza, stabile nella fonte
    responsabile_id  CHAR(36) NULL,                     -- users.id
    sostituto_id     CHAR(36) NULL,
    rinviata_al      DATE NULL,                         -- promemoria: non cambia la data di legge
    rinvio_motivo    VARCHAR(1000) NULL,
    rinvio_data      DATE NULL,                         -- la data della scadenza quando e' stata rinviata: se cambia il rinvio non vale piu'
    rinvio_da        VARCHAR(100) NULL,
    rinvio_il        DATETIME NULL,
    modificato_da    VARCHAR(100) NULL,
    updated_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_scadenzario_seguiti (ente_id, fonte, chiave),
    KEY ix_scadenzario_seguiti_responsabile (responsabile_id),
    KEY ix_scadenzario_seguiti_sostituto (sostituto_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS scadenzario_libere (
    id               CHAR(36) PRIMARY KEY,
    ente_id          CHAR(36) NOT NULL,
    data             DATE NOT NULL,
    titolo           VARCHAR(200) NOT NULL,
    oggetto          VARCHAR(255) NULL,                 -- contratto, sede, persona...
    dettaglio        VARCHAR(2000) NULL,
    voce             VARCHAR(60) NULL,                  -- scheda del menu di chi la vede; NULL = solo autore, responsabile e sostituto
    peso             VARCHAR(10) NOT NULL DEFAULT 'normale',
    chiusa_il        DATETIME NULL,
    chiusa_da        VARCHAR(100) NULL,
    chiusura_nota    VARCHAR(1000) NULL,
    creata_da_id     CHAR(36) NULL,                     -- users.id
    creata_il        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY ix_scadenzario_libere_aperte (ente_id, chiusa_il, data)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS scadenzario_impostazioni (
    ente_id          CHAR(36) PRIMARY KEY,
    email_unica      BOOLEAN NOT NULL DEFAULT FALSE,    -- vera: una sola e-mail del lunedi' per persona al posto di quelle dei moduli
    solleciti        BOOLEAN NOT NULL DEFAULT FALSE,    -- al responsabile della struttura, scadenze di peso alto passate
    aggiornato_da    VARCHAR(100) NULL,
    updated_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS cruscotto_impostazioni (
    ente_id          CHAR(36) PRIMARY KEY,
    soglie           JSON NOT NULL,
    aggiornato_da    VARCHAR(100) NULL,
    updated_at       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- Collazione di enti.id sulle tabelle nuove, poi le chiavi esterne (solo se mancano)
DROP PROCEDURE IF EXISTS aura_scad_collazione;
DROP PROCEDURE IF EXISTS aura_scad_fk;
DELIMITER $$
CREATE PROCEDURE aura_scad_collazione(IN tabella VARCHAR(64))
BEGIN
  DECLARE voluta VARCHAR(64);
  DECLARE attuale VARCHAR(64);
  SELECT COLLATION_NAME INTO voluta FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'enti' AND COLUMN_NAME = 'id';
  SELECT TABLE_COLLATION INTO attuale FROM information_schema.TABLES
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella;
  IF voluta <> attuale THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' CONVERT TO CHARACTER SET ', SUBSTRING_INDEX(voluta, '_', 1), ' COLLATE ', voluta);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
CREATE PROCEDURE aura_scad_fk(IN tabella VARCHAR(64), IN nome VARCHAR(64), IN colonna VARCHAR(64), IN riferimento VARCHAR(64), IN regola VARCHAR(20))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS
                 WHERE CONSTRAINT_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND CONSTRAINT_NAME = nome) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD CONSTRAINT ', nome, ' FOREIGN KEY (', colonna, ') REFERENCES ',
                           riferimento, '(id) ON DELETE ', regola);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_scad_collazione('scadenzario_seguiti');
CALL aura_scad_collazione('scadenzario_libere');
CALL aura_scad_collazione('scadenzario_impostazioni');
CALL aura_scad_collazione('cruscotto_impostazioni');
CALL aura_scad_fk('scadenzario_seguiti', 'fk_scad_seguiti_ente', 'ente_id', 'enti', 'CASCADE');
CALL aura_scad_fk('scadenzario_seguiti', 'fk_scad_seguiti_responsabile', 'responsabile_id', 'users', 'SET NULL');
CALL aura_scad_fk('scadenzario_seguiti', 'fk_scad_seguiti_sostituto', 'sostituto_id', 'users', 'SET NULL');
CALL aura_scad_fk('scadenzario_libere', 'fk_scad_libere_ente', 'ente_id', 'enti', 'CASCADE');
CALL aura_scad_fk('scadenzario_libere', 'fk_scad_libere_autore', 'creata_da_id', 'users', 'SET NULL');
CALL aura_scad_fk('scadenzario_impostazioni', 'fk_scad_impostazioni_ente', 'ente_id', 'enti', 'CASCADE');
CALL aura_scad_fk('cruscotto_impostazioni', 'fk_cruscotto_impostazioni_ente', 'ente_id', 'enti', 'CASCADE');
DROP PROCEDURE aura_scad_collazione;
DROP PROCEDURE aura_scad_fk;

-- Controlli finali: tutte «OK»
SELECT t.nome AS tabella,
       IF(EXISTS (SELECT 1 FROM information_schema.tables x
                  WHERE x.table_schema = DATABASE() AND x.table_name = t.nome), 'OK', 'MANCA') AS esito
FROM (SELECT 'scadenzario_seguiti' AS nome UNION ALL SELECT 'scadenzario_libere' UNION ALL SELECT 'scadenzario_impostazioni'
      UNION ALL SELECT 'cruscotto_impostazioni') t;
