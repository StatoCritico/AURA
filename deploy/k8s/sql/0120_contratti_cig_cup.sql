-- AURA - Contratti: CIG e CUP separati dal contratto, campi nuovi del contratto (anche quelli del modulo
-- RUP), via contratti_aura (20/12/2026, modulo RUP; ripresa della 0098 del ramo aura/contratti-proposte
-- del 10/12/2026, mai eseguita: progettazione/aura_contratti.md, «CIG, CUP e proposte dei RUP»).
--
-- Regola (decisione dell'utente del 10/12/2026, confermata dal 18/12 con AURA unica interfaccia
-- dell'archivio): la struttura della tabella `contratti` cambia SOLO aggiungendo colonne che possono
-- restare vuote (NULL): trigger (0109), storico e copie verso Bitrix24, che leggono le colonne di sempre
-- (codice, anno, categoria, ..., cig, cup, importo, determina_*, data_inizio, data_fine, rup_email,
-- percorso_cartella), continuano a funzionare. Nessuna colonna si rinomina o si toglie:
--   oggetto_compatto = colonna esistente `oggetto_breve` (nome della cartella);
--   `titolo` resta (AURA lo scrive uguale ai primi 255 caratteri di oggetto_esteso);
--   `cig` resta = CIG principale, `cup` resta = CUP principale (li scrive AURA).
--
-- 1. colonne nuove di `contratti` (solo se mancano);
-- 2. tabella `cig` (un contratto ha zero, uno o piu' CIG; un CIG appartiene a un solo contratto);
-- 3. anagrafica `cup` e collegamento `contratti_cup` (decisione dell'utente del 10/12, ore 23:57: un
--    contratto ha zero, uno o piu' CUP, al massimo uno principale; lo stesso CUP serve piu' contratti
--    dello stesso progetto: progettazione, lavori, DL);
-- 4. dati: una riga `cig` (tipo principale) per ogni contratti.cig non vuoto, una riga `cup` per
--    ogni contratti.cup valido con il collegamento principale; contratti_aura.data_nascita ->
--    contratti.data_avvio_procedura (solo dove e' vuota); poi la tabella contratti_aura si toglie.
--
-- I trigger del codice (0109) non cambiano: il modulo RUP crea per ora solo affidamenti diretti (AAXNN).
--
-- Un'installazione nuova (senza le tabelle dei dati dell'ufficio tecnico) crea solo `cig` e `cup`,
-- senza chiavi esterne verso `contratti`: rieseguendo il file dopo la fusione si aggiungono.
-- Rieseguibile: ogni passo controlla prima che cosa c'e' gia'.

-- Sicurezza: va eseguito sul database di AURA, mai sul vecchio database `nocobase` (l'archivio).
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

-- aggiunge una colonna se la tabella c'e' e la colonna no (MySQL 8 non ha ADD COLUMN IF NOT EXISTS)
DROP PROCEDURE IF EXISTS aura_aggiungi_colonna;
DELIMITER $$
CREATE PROCEDURE aura_aggiungi_colonna(IN tabella VARCHAR(64), IN colonna VARCHAR(64), IN definizione VARCHAR(500))
BEGIN
  IF EXISTS (SELECT 1 FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella)
     AND NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND COLUMN_NAME = colonna) THEN
    SET @aura_sql = CONCAT('ALTER TABLE `', tabella, '` ADD COLUMN `', colonna, '` ', definizione);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;

-- 1. Colonne nuove di `contratti` (tutte NULL; nei modelli ORM facoltative "v11")
CALL aura_aggiungi_colonna('contratti', 'oggetto_rup', 'TEXT NULL COMMENT ''Descrizione scritta dal RUP nel modulo''');
CALL aura_aggiungi_colonna('contratti', 'oggetto_esteso', 'TEXT NULL COMMENT ''Oggetto completo validato dagli amministrativi''');
CALL aura_aggiungi_colonna('contratti', 'proposta_id', 'CHAR(36) NULL COMMENT ''Modulo RUP (proposte_contratto.id) da cui e nato''');
CALL aura_aggiungi_colonna('contratti', 'referente_amministrativo', 'VARCHAR(255) NULL COMMENT ''E-mail dell amministrativo che segue il contratto''');
CALL aura_aggiungi_colonna('contratti', 'dec_nome', 'VARCHAR(150) NULL COMMENT ''DEC o DL''');
CALL aura_aggiungi_colonna('contratti', 'dec_email', 'VARCHAR(255) NULL');
CALL aura_aggiungi_colonna('contratti', 'importo_base', 'DECIMAL(14,2) NULL COMMENT ''Importo a base di gara (importo = aggiudicato)''');
CALL aura_aggiungi_colonna('contratti', 'importo_opzioni', 'DECIMAL(14,2) NULL');
CALL aura_aggiungi_colonna('contratti', 'importo_sicurezza', 'DECIMAL(14,2) NULL');
CALL aura_aggiungi_colonna('contratti', 'importo_incentivi', 'DECIMAL(14,2) NULL');
CALL aura_aggiungi_colonna('contratti', 'oneri_percentuale', 'DECIMAL(5,2) NULL');
CALL aura_aggiungi_colonna('contratti', 'procedura', 'VARCHAR(40) NULL COMMENT ''Elenco PROCEDURE di common/contratti/proposte.py''');
CALL aura_aggiungi_colonna('contratti', 'operatori_invitati', 'SMALLINT NULL');
CALL aura_aggiungi_colonna('contratti', 'provvedimento_tipo', 'VARCHAR(20) NULL COMMENT ''determina, delibera, scheda_istruttoria, protocollo''');
CALL aura_aggiungi_colonna('contratti', 'finanziamento', 'VARCHAR(40) NULL COMMENT ''Elenco FINANZIAMENTI di common/contratti/proposte.py''');
CALL aura_aggiungi_colonna('contratti', 'finanziamento_dettaglio', 'VARCHAR(255) NULL');
CALL aura_aggiungi_colonna('contratti', 'incentivi', 'VARCHAR(12) NULL COMMENT ''si, no, non_dovuto''');
CALL aura_aggiungi_colonna('contratti', 'data_stipula', 'DATE NULL');
CALL aura_aggiungi_colonna('contratti', 'durata_giorni', 'INT NULL');
CALL aura_aggiungi_colonna('contratti', 'cui', 'VARCHAR(21) NULL COMMENT ''Codice unico di intervento (programmazione)''');
-- dati del modulo RUP che restano nel contratto (20/12/2026)
CALL aura_aggiungi_colonna('contratti', 'natura', 'VARCHAR(30) NULL COMMENT ''lavori, servizi, servizi_intellettuali, fornitura, fornitura_posa''');
CALL aura_aggiungi_colonna('contratti', 'cpv', 'VARCHAR(12) NULL COMMENT ''CPV principale, es. 45331000-6''');
CALL aura_aggiungi_colonna('contratti', 'cpv_secondari', 'JSON NULL COMMENT ''Altri codici CPV''');
CALL aura_aggiungi_colonna('contratti', 'ccnl', 'VARCHAR(255) NULL COMMENT ''CCNL applicato (ufficio amministrativo)''');
CALL aura_aggiungi_colonna('contratti', 'cse_nome', 'VARCHAR(150) NULL COMMENT ''Coordinatore della sicurezza in esecuzione (lavori)''');
CALL aura_aggiungi_colonna('contratti', 'cse_email', 'VARCHAR(255) NULL');
CALL aura_aggiungi_colonna('contratti', 'sicurezza', 'VARCHAR(40) NULL COMMENT ''Documento sulla sicurezza del modulo RUP (PSC, DUVRI, informativa...)''');
CALL aura_aggiungi_colonna('contratti', 'importo_manodopera', 'DECIMAL(14,2) NULL COMMENT ''Costo della manodopera''');
CALL aura_aggiungi_colonna('contratti', 'iva_percentuale', 'DECIMAL(5,2) NULL');
CALL aura_aggiungi_colonna('contratti', 'data_opzione', 'DATE NULL COMMENT ''Data entro cui si puo usare l opzione''');
-- c'e' gia' dove il servizio di documenti l'ha creata (D73): si aggiunge solo se manca
CALL aura_aggiungi_colonna('contratti', 'data_avvio_procedura', 'DATE NULL COMMENT ''Avvio del procedimento (decide il codice degli appalti)''');

-- 2. CIG: una riga per CIG (colonne di sistema come le altre tabelle dei dati)
CREATE TABLE IF NOT EXISTS cig (
    id                    BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    uuid                  CHAR(36) NOT NULL,
    contratto_id          BIGINT UNSIGNED NULL COMMENT 'NULL = CIG da abbinare a un contratto',
    cig                   VARCHAR(10) NOT NULL,
    tipo                  VARCHAR(20) NULL COMMENT 'principale, lotto, derivato, integrativo, ordinativo',
    stato                 VARCHAR(20) NOT NULL DEFAULT 'attivo' COMMENT 'attivo, concluso, annullato',
    sostituito_da         VARCHAR(10) NULL,
    sistema               VARCHAR(10) NULL COMMENT 'smartcig, simog, pcp (calcolato dal codice)',
    piattaforma           VARCHAR(20) NULL COMMENT 'SATER, PCP, MePA, altro',
    id_appalto            VARCHAR(40) NULL,
    scheda                VARCHAR(12) NULL COMMENT 'AD3, AD5, P1_16...',
    numero_gara           VARCHAR(20) NULL,
    cig_accordo_quadro    VARCHAR(10) NULL,
    cpv                   VARCHAR(12) NULL,
    categoria_prevalente  VARCHAR(10) NULL,
    oggetto               TEXT NULL,
    importo               DECIMAL(14,2) NULL,
    importo_sicurezza     DECIMAL(14,2) NULL,
    data_acquisizione     DATE NULL,
    rup_anac              VARCHAR(150) NULL,
    registro_sater        VARCHAR(20) NULL,
    valido_dal            DATE NOT NULL,
    valido_al             DATE NULL,
    origine               VARCHAR(30) NOT NULL DEFAULT 'aura',
    creato_il             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    creato_da             VARCHAR(60) NULL,
    modificato_il         DATETIME NULL,
    modificato_da         VARCHAR(60) NULL,
    note                  TEXT NULL,
    UNIQUE KEY uq_cig_cig (cig),
    KEY ix_cig_contratto (contratto_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- 3. CUP: anagrafica (un CUP puo' servire piu' contratti) e collegamento contratti_cup
CREATE TABLE IF NOT EXISTS cup (
    id                    BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    uuid                  CHAR(36) NOT NULL,
    codice                VARCHAR(15) NOT NULL COMMENT 'Formato ^[A-Z][0-9]{2}[A-Z][0-9]{11}$',
    descrizione           TEXT NULL,
    finanziamento         VARCHAR(40) NULL,
    valido_dal            DATE NOT NULL,
    valido_al             DATE NULL,
    origine               VARCHAR(30) NOT NULL DEFAULT 'aura',
    creato_il             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    creato_da             VARCHAR(60) NULL,
    modificato_il         DATETIME NULL,
    modificato_da         VARCHAR(60) NULL,
    note                  TEXT NULL,
    UNIQUE KEY uq_cup_codice (codice)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS contratti_cup (
    id                    BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    uuid                  CHAR(36) NOT NULL,
    contratto_id          BIGINT UNSIGNED NOT NULL,
    cup_id                BIGINT UNSIGNED NOT NULL,
    principale            TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'al massimo uno per contratto (controllo nel codice); = contratti.cup',
    valido_dal            DATE NOT NULL,
    valido_al             DATE NULL,
    origine               VARCHAR(30) NOT NULL DEFAULT 'aura',
    creato_il             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    creato_da             VARCHAR(60) NULL,
    modificato_il         DATETIME NULL,
    modificato_da         VARCHAR(60) NULL,
    note                  TEXT NULL,
    UNIQUE KEY uq_contratti_cup (contratto_id, cup_id),
    KEY ix_contratti_cup_cup (cup_id),
    CONSTRAINT fk_contratti_cup_cup FOREIGN KEY (cup_id) REFERENCES cup(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- chiavi esterne verso contratti, solo se le tabelle ci sono, se mancano e se i tipi
-- coincidono (contratti.id BIGINT UNSIGNED); altrimenti un messaggio e si va avanti
DROP PROCEDURE IF EXISTS aura_chiavi_cig_cup;
DELIMITER $$
CREATE PROCEDURE aura_chiavi_cig_cup()
BEGIN
  DECLARE tipo_id VARCHAR(64) DEFAULT NULL;
  SELECT LOWER(COLUMN_TYPE) INTO tipo_id FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti' AND COLUMN_NAME = 'id' LIMIT 1;
  IF tipo_id IS NULL THEN
    SELECT 'Tabella contratti assente (installazione nuova): cig e contratti_cup create senza chiave esterna verso contratti' AS avviso;
  ELSEIF tipo_id NOT LIKE 'bigint%unsigned' THEN
    SELECT CONCAT('contratti.id e'' ', tipo_id, ': chiavi esterne di cig e contratti_cup non aggiunte') AS avviso;
  ELSE
    IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA = DATABASE()
                   AND TABLE_NAME = 'cig' AND CONSTRAINT_NAME = 'fk_cig_contratto') THEN
      ALTER TABLE cig ADD CONSTRAINT fk_cig_contratto FOREIGN KEY (contratto_id) REFERENCES contratti(id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.TABLE_CONSTRAINTS WHERE TABLE_SCHEMA = DATABASE()
                   AND TABLE_NAME = 'contratti_cup' AND CONSTRAINT_NAME = 'fk_contratti_cup_contratto') THEN
      ALTER TABLE contratti_cup ADD CONSTRAINT fk_contratti_cup_contratto FOREIGN KEY (contratto_id) REFERENCES contratti(id);
    END IF;
  END IF;
END$$
DELIMITER ;
CALL aura_chiavi_cig_cup();
DROP PROCEDURE aura_chiavi_cig_cup;

-- 4. Dati
DROP PROCEDURE IF EXISTS aura_dati_0120;
DELIMITER $$
CREATE PROCEDURE aura_dati_0120()
BEGIN
  DECLARE ci_sono_contratti INT DEFAULT 0;
  DECLARE c_e_contratti_aura INT DEFAULT 0;
  SELECT COUNT(*) INTO ci_sono_contratti FROM information_schema.TABLES
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti';
  SELECT COUNT(*) INTO c_e_contratti_aura FROM information_schema.TABLES
   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti_aura';

  IF ci_sono_contratti > 0 THEN
    -- CIG usati da piu' contratti (un errore da correggere a mano): si segnalano; la riga cig va al
    -- contratto con l'id piu' basso
    SELECT UPPER(TRIM(cig)) AS cig_su_piu_contratti, GROUP_CONCAT(codice ORDER BY id) AS contratti
      FROM contratti WHERE TRIM(COALESCE(cig, '')) <> ''
     GROUP BY UPPER(TRIM(cig)) HAVING COUNT(*) > 1;

    -- una riga cig (principale) per ogni contratti.cig non vuoto che non c'e' ancora
    INSERT INTO cig (uuid, contratto_id, cig, tipo, stato, sistema, valido_dal, origine, creato_il, creato_da, modificato_da)
    SELECT UUID(), k.contratto_id, k.cig, 'principale', 'attivo',
           CASE WHEN k.cig REGEXP '^[XYZ]' THEN 'smartcig'
                WHEN k.cig REGEXP '^[0-9]{7}' THEN 'simog'
                WHEN k.cig REGEXP '^[AB]' THEN 'pcp' END,
           CURDATE(), 'aura', NOW(), 'migrazione_0120', 'migrazione_0120'
      FROM (SELECT UPPER(TRIM(cig)) AS cig, MIN(id) AS contratto_id FROM contratti
             WHERE TRIM(COALESCE(cig, '')) <> '' GROUP BY UPPER(TRIM(cig))) k
     WHERE NOT EXISTS (SELECT 1 FROM cig x WHERE x.cig = k.cig COLLATE utf8mb4_unicode_ci);

    -- un cup per ogni contratti.cup distinto e valido; i non validi restano solo nel testo
    INSERT INTO cup (uuid, codice, valido_dal, origine, creato_il, creato_da, modificato_da)
    SELECT UUID(), k.codice, CURDATE(), 'aura', NOW(), 'migrazione_0120', 'migrazione_0120'
      FROM (SELECT DISTINCT UPPER(TRIM(cup)) AS codice FROM contratti
             WHERE UPPER(TRIM(COALESCE(cup, ''))) REGEXP '^[A-Z][0-9]{2}[A-Z][0-9]{11}$') k
     WHERE NOT EXISTS (SELECT 1 FROM cup x WHERE x.codice = k.codice COLLATE utf8mb4_unicode_ci);

    -- collegamento principale di ogni contratto al suo CUP (contratti.cup resta il testo)
    INSERT INTO contratti_cup (uuid, contratto_id, cup_id, principale, valido_dal, origine, creato_il, creato_da, modificato_da)
    SELECT UUID(), c.id, u.id, 1, CURDATE(), 'aura', NOW(), 'migrazione_0120', 'migrazione_0120'
      FROM contratti c JOIN cup u ON u.codice = UPPER(TRIM(c.cup)) COLLATE utf8mb4_unicode_ci
     WHERE NOT EXISTS (SELECT 1 FROM contratti_cup x WHERE x.contratto_id = c.id AND x.cup_id = u.id)
       AND NOT EXISTS (SELECT 1 FROM contratti_cup y WHERE y.contratto_id = c.id AND y.principale = 1);

    SELECT cup AS cup_non_valido, GROUP_CONCAT(codice ORDER BY id) AS contratti
      FROM contratti
     WHERE TRIM(COALESCE(cup, '')) <> ''
       AND NOT (UPPER(TRIM(cup)) REGEXP '^[A-Z][0-9]{2}[A-Z][0-9]{11}$')
     GROUP BY cup;
  END IF;

  IF c_e_contratti_aura > 0 THEN
    IF ci_sono_contratti > 0 THEN
      -- data di nascita di AURA -> data di avvio della procedura, solo dove e' vuota
      UPDATE contratti c
        JOIN (SELECT contratto_id, MIN(data_nascita) AS nascita FROM contratti_aura
               WHERE data_nascita IS NOT NULL GROUP BY contratto_id) a ON a.contratto_id = c.id
         SET c.data_avvio_procedura = a.nascita
       WHERE c.data_avvio_procedura IS NULL;
      DROP TABLE contratti_aura;
    ELSEIF NOT EXISTS (SELECT 1 FROM contratti_aura LIMIT 1) THEN
      DROP TABLE contratti_aura;  -- installazione nuova: vuota
    ELSE
      SELECT 'contratti_aura ha dati ma la tabella contratti non c''e'': contratti_aura NON tolta' AS avviso;
    END IF;
  END IF;
END$$
DELIMITER ;
CALL aura_dati_0120();
DROP PROCEDURE aura_dati_0120;
DROP PROCEDURE aura_aggiungi_colonna;

-- Verifica: colonne nuove di contratti (31 se la tabella c'e'), righe di cig e cup, contratti_aura tolta
SELECT COUNT(*) AS colonne_nuove_contratti FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'contratti'
   AND COLUMN_NAME IN ('oggetto_rup', 'oggetto_esteso', 'proposta_id', 'referente_amministrativo', 'dec_nome',
                       'dec_email', 'importo_base', 'importo_opzioni', 'importo_sicurezza', 'importo_incentivi',
                       'oneri_percentuale', 'procedura', 'operatori_invitati', 'provvedimento_tipo', 'finanziamento',
                       'finanziamento_dettaglio', 'incentivi', 'data_stipula', 'durata_giorni', 'cui',
                       'data_avvio_procedura', 'natura', 'cpv', 'cpv_secondari', 'ccnl', 'cse_nome', 'cse_email',
                       'sicurezza', 'importo_manodopera', 'iva_percentuale', 'data_opzione');
SELECT (SELECT COUNT(*) FROM cig) AS righe_cig, (SELECT COUNT(*) FROM cup) AS righe_cup,
       (SELECT COUNT(*) FROM contratti_cup) AS righe_contratti_cup,
       (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE()
         AND TABLE_NAME = 'contratti_aura') AS contratti_aura_presente;
