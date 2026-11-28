-- AURA, area contratti (progettazione/aura_contratti.md): tabelle di riferimento.
-- Tipi di contratto, codici degli appalti, tipi di ruolo, classificazione degli interventi,
-- categorie. Comuni all'installazione (AURA serve un solo ente; i codici sono nazionali).
-- Le voci iniziali sono una base: si completano dall'app o con l'importazione da NocoBase
-- (deploy/manutenzione/importa_nocobase_contratti.py). Tabelle nuove: si può rilanciare
-- (INSERT IGNORE sulle chiavi uniche).

CREATE TABLE IF NOT EXISTS tipi_contratto (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    codice       VARCHAR(50),
    nome         VARCHAR(255) NOT NULL,
    descrizione  TEXT,
    -- famiglia: affidamento, accordo_quadro, contratto_applicativo, incarico_professionale
    macro        VARCHAR(30) NOT NULL,
    ordine       INT NOT NULL DEFAULT 0,
    attivo       BOOLEAN NOT NULL DEFAULT TRUE,
    nocobase_id  VARCHAR(64),
    UNIQUE KEY uq_tipi_contratto_codice (codice)
) ENGINE=InnoDB;

-- Evoluzioni del codice degli appalti dal D.Lgs. 50/2016. Il CCNN progressivo si assegna al
-- contratto quando nasce (data di avvio del procedimento), così i modelli seguono la
-- disciplina vigente alla sua nascita. Date di vigenza da Gazzetta Ufficiale/Normattiva
-- (fonti in progettazione/aura_contratti.md); per il D.Lgs. 36/2023 si usa la data di
-- efficacia (1/7/2023: abrogazione del D.Lgs. 50/2016), non l'entrata in vigore (1/4/2023).
CREATE TABLE IF NOT EXISTS codici_appalti (
    id                     INT AUTO_INCREMENT PRIMARY KEY,
    ccnn                   VARCHAR(10) NOT NULL,
    denominazione          VARCHAR(255) NOT NULL,
    riferimento_normativo  VARCHAR(500),
    urn_normattiva         VARCHAR(255),
    vigenza_inizio         DATE,
    vigenza_fine           DATE,
    note                   TEXT,
    nocobase_id            VARCHAR(64),
    UNIQUE KEY uq_codici_appalti_ccnn (ccnn)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tipi_ruolo (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    codice       VARCHAR(50),
    nome         VARCHAR(255) NOT NULL,
    descrizione  TEXT,
    ordine       INT NOT NULL DEFAULT 0,
    attivo       BOOLEAN NOT NULL DEFAULT TRUE,
    nocobase_id  VARCHAR(64),
    UNIQUE KEY uq_tipi_ruolo_codice (codice)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS classificazioni_intervento (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    codice       VARCHAR(50),
    nome         VARCHAR(255) NOT NULL,
    descrizione  TEXT,
    ordine       INT NOT NULL DEFAULT 0,
    attivo       BOOLEAN NOT NULL DEFAULT TRUE,
    nocobase_id  VARCHAR(64),
    UNIQUE KEY uq_classificazioni_intervento_codice (codice)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS categorie_contratto (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    codice       VARCHAR(50),
    nome         VARCHAR(255) NOT NULL,
    descrizione  TEXT,
    ordine       INT NOT NULL DEFAULT 0,
    attivo       BOOLEAN NOT NULL DEFAULT TRUE,
    nocobase_id  VARCHAR(64),
    UNIQUE KEY uq_categorie_contratto_codice (codice)
) ENGINE=InnoDB;

-- Voci iniziali -----------------------------------------------------------------------------

INSERT IGNORE INTO tipi_contratto (codice, nome, macro, ordine) VALUES
    ('AFF_DIRETTO',  'Affidamento diretto',            'affidamento', 10),
    ('AFF_NEGOZIATA','Procedura negoziata',            'affidamento', 20),
    ('AFF_APERTA',   'Procedura aperta',               'affidamento', 30),
    ('AQ',           'Accordo quadro',                 'accordo_quadro', 40),
    ('APPLICATIVO',  'Contratto applicativo',          'contratto_applicativo', 50),
    ('INC_PROF',     'Incarico professionale',         'incarico_professionale', 60),
    ('INC_ENERGY',   'Incarico Energy',                'incarico_professionale', 70),
    ('INC_OCCAS',    'Incarico occasionale',           'incarico_professionale', 80);

INSERT IGNORE INTO codici_appalti (ccnn, denominazione, riferimento_normativo, urn_normattiva, vigenza_inizio, vigenza_fine, note) VALUES
    ('CC01', 'Codice dei contratti pubblici (D.Lgs. 50/2016)',
     'D.Lgs. 18 aprile 2016, n. 50 (GU n. 91 del 19/04/2016)',
     'urn:nir:stato:decreto.legislativo:2016-04-18;50', '2016-04-19', '2019-04-18',
     'In vigore dal giorno della pubblicazione; abrogato dal 1/7/2023 (art. 226 D.Lgs. 36/2023), si applica ai procedimenti in corso.'),
    ('CC02', 'D.Lgs. 50/2016 come modificato dallo "Sblocca cantieri" (D.L. 32/2019)',
     'D.L. 18 aprile 2019, n. 32 (GU n. 92 del 18/04/2019), conv. L. 14 giugno 2019, n. 55',
     'urn:nir:stato:decreto.legge:2019-04-18;32', '2019-04-19', '2020-07-16',
     'Legge di conversione in vigore dal 18/6/2019.'),
    ('CC03', 'D.Lgs. 50/2016 come modificato dal D.L. Semplificazioni (D.L. 76/2020)',
     'D.L. 16 luglio 2020, n. 76 (GU n. 178 del 16/07/2020), conv. L. 11 settembre 2020, n. 120',
     'urn:nir:stato:decreto.legge:2020-07-16;76', '2020-07-17', '2021-05-31',
     'Legge di conversione in vigore dal 15/9/2020.'),
    ('CC04', 'D.Lgs. 50/2016 come modificato dal D.L. Semplificazioni-bis/PNRR (D.L. 77/2021)',
     'D.L. 31 maggio 2021, n. 77 (GU n. 129 del 31/05/2021), conv. L. 29 luglio 2021, n. 108',
     'urn:nir:stato:decreto.legge:2021-05-31;77', '2021-06-01', '2023-06-30', NULL),
    ('CC05', 'Nuovo codice dei contratti pubblici (D.Lgs. 36/2023)',
     'D.Lgs. 31 marzo 2023, n. 36 (GU n. 77 del 31/03/2023, S.O. n. 12)',
     'urn:nir:stato:decreto.legislativo:2023-03-31;36', '2023-07-01', '2024-12-30',
     'In vigore dal 1/4/2023, efficace dal 1/7/2023 (art. 229): si usa la data di efficacia.'),
    ('CC06', 'D.Lgs. 36/2023 con il correttivo (D.Lgs. 209/2024)',
     'D.Lgs. 31 dicembre 2024, n. 209 (GU n. 305 del 31/12/2024, S.O. n. 45)',
     'urn:nir:stato:decreto.legislativo:2024-12-31;209', '2024-12-31', NULL,
     'In vigore il giorno della pubblicazione, senza disciplina transitoria generale.');

INSERT IGNORE INTO tipi_ruolo (codice, nome, ordine) VALUES
    ('RUP',  'Responsabile unico del progetto/procedimento', 10),
    ('DL',   'Direttore dei lavori', 20),
    ('DO',   'Direttore operativo', 30),
    ('IC',   'Ispettore di cantiere', 40),
    ('CSP',  'Coordinatore per la sicurezza in progettazione', 50),
    ('CSE',  'Coordinatore per la sicurezza in esecuzione', 60),
    ('DEC',  'Direttore dell''esecuzione del contratto', 70),
    ('PROG', 'Progettista', 80),
    ('VER',  'Verificatore del progetto', 90),
    ('COLL', 'Collaudatore / verificatore di conformità', 100);

INSERT IGNORE INTO categorie_contratto (codice, nome, ordine) VALUES
    ('LAVORI',     'Lavori', 10),
    ('FORNITURE',  'Forniture', 20),
    ('SERVIZI',    'Servizi', 30),
    ('SIA',        'Servizi di ingegneria e architettura', 40),
    ('CONCESSIONI','Concessioni', 50),
    ('MISTO',      'Appalto misto', 60);

-- Le classificazioni degli interventi vengono dalla tabella NocoBase: nessuna voce inventata.

-- Verifica
SELECT ccnn, denominazione, vigenza_inizio, vigenza_fine FROM codici_appalti ORDER BY ccnn;
