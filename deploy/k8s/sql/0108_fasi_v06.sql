-- AURA - Atti: fasi dei contratti v06 (18/12/2026) al posto delle v04 (0063, regole del 9/11/2026, D108).
-- Fonte: progettazione/fasi/fasi_contratti_v06.xlsx, fogli «Fasi_v06» e «Corrispondenza» (colonne Cartella v04 ->
-- Cartella v06; la v05 dell'11/12/2026 non è mai stata applicata). Le stesse fasi sono FASI_V06 in
-- common/fasi_contratti.py: common/tests/test_fasi_contratti.py verifica che file, migrazione e codice coincidano.
--
-- Gruppi (dal codice, common/fasi_contratti.GRUPPI): 00-29 Affidamento (era «Amministrazione» 00-20),
-- 30-39 Progettazione, 40-60 Esecuzione, 61-90 Altre fasi, 91-98 Chiusura, 99 Archivio.
-- Le cartelle sul disco NON si rinominano: AURA crea le cartelle v06 e riconosce quelle esistenti con i nomi
-- v04, v05 o v06 (common/fasi_contratti.riconosci_cartella).
--
-- Cosa fa, per ogni ente:
--  1. colonne nuove della tabella fasi: parole_chiave, bitrix_lavori, bitrix_servizi;
--  2. le fasi v04 diventano le fasi v06 corrispondenti SULLA STESSA RIGA (stesso id): gli atti
--     (bozze.fase_id) seguono la fase senza essere toccati. Poiché i codici si scambiano (09_Atto -> 23,
--     23_Esecutivo -> 34…) le righe v04 passano prima per un codice provvisorio (A0-J9);
--  3. le altre righe che occupano un codice v06 (fasi provvisorie della v03 disattivate, fasi aggiunte a
--     mano) passano a un codice K0-T9 e si disattivano (non si cancellano: gli atti le conservano);
--  4. i modelli di atto (modelli_atto) con classificazione.fasi passano dai codici v04 ai v06 (definizione e
--     riga «fasi: [...]» del sorgente YAML);
--  5. si inseriscono le 13 fasi nuove (00, 03, 05, 06, 09, 10, 12, 13, 16, 17, 21, 31 DOCFAP, 32 DIP) e si
--     aggiornano tutte le 52 fasi v06 (nome, cartella, descrizione, ordine, parole chiave, fasi Bitrix24), attive.
-- I codici «(libero)» del file non sono fasi. La cartella _Lavoro non è una fase.
-- Si può rilanciare: i passi 2-4 agiscono solo finché ci sono fasi con il nome della cartella v04.

-- 1. colonne nuove
SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'fasi' AND COLUMN_NAME = 'parole_chiave');
SET @sql := IF(@manca, 'ALTER TABLE fasi ADD COLUMN parole_chiave TEXT NULL AFTER descrizione', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'fasi' AND COLUMN_NAME = 'bitrix_lavori');
SET @sql := IF(@manca, 'ALTER TABLE fasi ADD COLUMN bitrix_lavori VARCHAR(60) NULL AFTER parole_chiave', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

SET @manca := (SELECT COUNT(*) = 0 FROM information_schema.COLUMNS
               WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'fasi' AND COLUMN_NAME = 'bitrix_servizi');
SET @sql := IF(@manca, 'ALTER TABLE fasi ADD COLUMN bitrix_servizi VARCHAR(60) NULL AFTER bitrix_lavori', 'DO 0');
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

-- tabelle di appoggio (cancellate in fondo)
SET @coll_fasi := (SELECT COLLATION_NAME FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'fasi' AND COLUMN_NAME = 'nome_sottocartella');
DROP TABLE IF EXISTS tmp_fasi_v06;
CREATE TABLE tmp_fasi_v06 (
    codice         CHAR(2) PRIMARY KEY,
    nome           VARCHAR(150) NOT NULL,
    cartella       VARCHAR(200) NOT NULL,
    ordine         INT NOT NULL,
    descrizione    TEXT,
    parole_chiave  TEXT,
    bitrix_lavori  VARCHAR(60),
    bitrix_servizi VARCHAR(60)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- stessa collazione della tabella fasi (in produzione fasi è utf8mb4_unicode_ci e il database ha utf8mb4_0900_ai_ci)
SET @sql := CONCAT('ALTER TABLE tmp_fasi_v06 CONVERT TO CHARACTER SET utf8mb4 COLLATE ', @coll_fasi);
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

INSERT INTO tmp_fasi_v06 (codice, nome, cartella, ordine, descrizione, parole_chiave, bitrix_lavori, bitrix_servizi)
              SELECT '00' AS codice, 'Corrisp' AS nome, '00_Corrisp' AS cartella, 0 AS ordine,
                     'Corrispondenza con operatori economici, uffici ed enti non legata a una fase precisa; può servire in qualsiasi momento' AS descrizione,
                     'CORRISP, PEC, NOTA, COMUNICAZION' AS parole_chiave, NULL AS bitrix_lavori, NULL AS bitrix_servizi
    UNION ALL SELECT '01', 'Istruttoria', '01_Istruttoria', 10,
                     'Modulo rup, dichiarazioni RUP/DEC (conflitto d\'interessi), preventivo',
                     'ISTRUTT, SCHEDA, DICHIARAZ, DICH RUP, CONFLITT, DICASS, PARCELL', 'Attivazione', 'Pianificazione'
    UNION ALL SELECT '02', 'Normativa', '02_Normativa', 20,
                     'Normativa, circolari, esempi di atti riferiti al contratto (in futuro passerà all\'assistente di AURA)',
                     NULL, NULL, NULL
    UNION ALL SELECT '03', 'Allegati', '03_Allegati', 30,
                     'CSA, disciplinare, elaborati progettuali e documenti posti a base dell\'affidamento',
                     'CSA, DISCIPLINARE, ELABORATI, CAPITOLATO, RELAZION, PROGETTO, DUVRI, PSC, CME', 'Attivazione', 'Pianificazione'
    UNION ALL SELECT '05', 'Indizione', '05_Indizione', 50,
                     'Determina/decisione a contrarre, atto di indizione della procedura',
                     'INDIZIONE, A CONTRARRE', NULL, NULL
    UNION ALL SELECT '06', 'Pubblicazioni', '06_Pubblicazioni', 60,
                     'Bandi, avvisi, avviso esplorativo/indagine di mercato, esiti pubblicati',
                     'BANDO, AVVISO, AVVISO ESPLORATIVO, INDAGINE DI MERCATO, PUBBLICAZ, ESITO', NULL, NULL
    UNION ALL SELECT '08', 'Invito', '08_Invito', 80,
                     'Lettera/mail d\'invito, richiesta di preventivo, disponibilità',
                     'INVITO, DISPONIBILIT, MAIL, RICHIESTA, TRATTATIVA, GARA', NULL, 'Offerta'
    UNION ALL SELECT '09', 'CIG CUP', '09_CIG_CUP', 90,
                     'Acquisizione di CIG e CUP, schede ANAC',
                     'CIG, CUP, AVCP, SIMOG', 'Attivazione', 'Pianificazione'
    UNION ALL SELECT '10', 'Quesiti', '10_Quesiti', 100,
                     'Chiarimenti richiesti dagli operatori e risposte',
                     'QUESIT, CHIARIMENT', NULL, NULL
    UNION ALL SELECT '12', 'Busta Amm', '12_Busta_Amm', 120,
                     'Busta amministrativa dell\'operatore: DGUE, dichiarazioni, patto di integrità, tracciabilità',
                     'BUSTA AMM, BS AMM, DGUE, PATTO, TRACCIABILIT', NULL, 'Offerta'
    UNION ALL SELECT '13', 'Busta Tec', '13_Busta_Tec', 130,
                     'Offerta tecnica; se più d\'una, una sottocartella per offerente',
                     'BUSTA TEC, BS TEC, OFFERTA TECNICA', NULL, 'Offerta'
    UNION ALL SELECT '14', 'Busta Eco', '14_Busta_Eco', 140,
                     'Offerta economica, preventivi ricevuti; se più d\'una, una sottocartella per offerente. Se c\'è una sola fase di offerta si usa solo questa',
                     'OFFERT, PREVENTIV, BS ECON, OFFERTA ECONOMICA, CONFRONTO', NULL, 'Offerta'
    UNION ALL SELECT '16', 'Commissione', '16_Commissione', 160,
                     'Nomina della commissione giudicatrice, dichiarazioni e curricula dei commissari',
                     'COMMISSION, COMMISSARI', NULL, NULL
    UNION ALL SELECT '17', 'Seggio Gara', '17_Seggio_Gara', 170,
                     'Nomina del seggio di gara e dichiarazioni dei componenti',
                     'SEGGIO', NULL, NULL
    UNION ALL SELECT '18', 'Verbali', '18_Verbali', 180,
                     'Verbali di gara (sedute pubbliche e riservate); sostituisce 18_Moduli',
                     'VERBAL', NULL, NULL
    UNION ALL SELECT '20', 'Controlli', '20_Controlli', 200,
                     'Controlli dei requisiti presso altri enti: casellario, DURC, Agenzia delle Entrate, casse previdenziali, ANAC, visura camerale',
                     'CONTROLL, DURC, ANAC, REQUISITI, VERIFICH, CASELLARIO', NULL, NULL
    UNION ALL SELECT '21', 'Soccorso', '21_Soccorso', 210,
                     'Soccorso istruttorio: richieste di integrazione e risposte',
                     'SOCCORSO, INTEGRAZION', NULL, NULL
    UNION ALL SELECT '23', 'Aggiudicazione', '23_Aggiudicazione', 230,
                     'Atto di aggiudicazione/affidamento: determina, provvedimento, delibera, decreto',
                     'AGGIUDICAZ, DETERMINA, PROVVEDIMENTO, AFFIDAMENTO, DELIBERA, DECRETO, ADESIONE', NULL, 'Affidamento'
    UNION ALL SELECT '25', 'Deroghe', '25_Deroghe', 250,
                     'Richieste e autorizzazioni di deroga',
                     NULL, NULL, NULL
    UNION ALL SELECT '26', 'Accesso Atti', '26_Accesso_Atti', 260,
                     'Richieste di accesso agli atti e relativi riscontri; solo se c\'è una richiesta, in qualsiasi momento',
                     'ACCESSO, ACCESSO AGLI ATTI', NULL, NULL
    UNION ALL SELECT '29', 'Contratto', '29_Contratto', 290,
                     'Contratto/lettera contratto, cauzione, polizze',
                     'CONTRATTO, CAUZ, POLIZZ, SCONTO, STIPULA, GARANZIA', NULL, 'Affidamento'
    UNION ALL SELECT '31', 'DOCFAP', '31_DOCFAP', 310,
                     'Documento di fattibilità delle alternative progettuali (D.Lgs. 36/2023, allegato I.7)',
                     'DOCFAP, ALTERNATIVE PROGETTUALI', NULL, NULL
    UNION ALL SELECT '32', 'DIP', '32_DIP', 320,
                     'Documento di indirizzo alla progettazione (D.Lgs. 36/2023, allegato I.7)',
                     'DIP, INDIRIZZO ALLA PROGETTAZIONE, DPP', NULL, NULL
    UNION ALL SELECT '33', 'PFTE', '33_PFTE', 330,
                     'Progetto di fattibilità tecnico-economica (anche preliminare e definitivo dei codici precedenti)',
                     'PFTE, FATTIBILIT, PRELIMINARE, DEFINITIVO', NULL, NULL
    UNION ALL SELECT '34', 'Esecutivo', '34_Esecutivo', 340,
                     'Progetto esecutivo',
                     'ESECUTIVO', NULL, NULL
    UNION ALL SELECT '35', 'Verifica', '35_Verifica', 350,
                     'Verifica del progetto (rapporti di verifica, controdeduzioni)',
                     'VERIFICA PROGETTO, RAPPORTO DI VERIFICA', NULL, NULL
    UNION ALL SELECT '36', 'Validazione', '36_Validazione', 360,
                     'Validazione del progetto (verbale di validazione)',
                     'VALIDAZIONE', NULL, NULL
    UNION ALL SELECT '37', 'Pareri', '37_Pareri', 370,
                     'Pareri di enti',
                     'PARER', NULL, NULL
    UNION ALL SELECT '40', 'Professionisti', '40_Professionisti', 400,
                     'Riferimenti a progettista, CSE, DL, collaudatore ecc. (solo lavori)',
                     'PROFESSIONIST, PROGETTIST, CSE, CSP, DL, DIREZIONE, COORDINATORE', NULL, NULL
    UNION ALL SELECT '41', 'Modifiche', '41_Modifiche', 410,
                     'Modifiche contrattuali',
                     'MODIFIC', NULL, NULL
    UNION ALL SELECT '42', 'Opzioni', '42_Opzioni', 420,
                     'Attivazione di opzioni e integrazioni previste dal contratto',
                     NULL, NULL, NULL
    UNION ALL SELECT '43', 'Varianti', '43_Varianti', 430,
                     'Varianti',
                     'VARIANT', NULL, NULL
    UNION ALL SELECT '44', 'Ordini', '44_Ordini', 440,
                     'Ordinativi aggiuntivi (es. ordini integrativi sotto una convenzione); diversi dagli ordini di servizio all\'affidatario, che stanno in 48_Esecuzione',
                     'ORDINATIVO, ORDINE INTEGRATIVO, ORDINI INTEGRATIVI, ORD INTEGR', NULL, NULL
    UNION ALL SELECT '45', 'Fatture', '45_Fatture', 450,
                     'Fatture e pagamenti del contratto (per i lavori la contabilità resta in 49_Contab)',
                     NULL, NULL, NULL
    UNION ALL SELECT '47', 'Consegna', '47_Consegna', 470,
                     'Verbale di consegna lavori / avvio',
                     'CONSEGNA, AVVIO', 'Consegna lavori', NULL
    UNION ALL SELECT '48', 'Esecuzione', '48_Esecuzione', 480,
                     'Ordini di servizio, corrispondenza, verbali, documenti di esecuzione',
                     'ESECUZ, CORRISPONDENZA, ORDIN', 'Esecuzione', 'Esecuzione'
    UNION ALL SELECT '49', 'Contab', '49_Contab', 490,
                     'Contabilità: certificati di pagamento, SAL, fatture',
                     'CONTAB, SAL, FATTUR, CP, PAGAMENT, LIQUIDAZ, STATO AVANZAMENTO', NULL, NULL
    UNION ALL SELECT '50', 'Subaffidamenti', '50_Subaffidamenti', 500,
                     'Subaffidamenti (comunicati)',
                     'SUBAFF', NULL, NULL
    UNION ALL SELECT '51', 'Subappalti', '51_Subappalti', 510,
                     'Subappalti (verificati)',
                     'SUBAPP', NULL, NULL
    UNION ALL SELECT '52', 'Proroghe', '52_Proroghe', 520,
                     'Proroghe dei termini',
                     NULL, NULL, NULL
    UNION ALL SELECT '53', 'Sospensioni', '53_Sospensioni', 530,
                     'Verbali di sospensione e ripresa',
                     'SOSPENS', 'Sospensione', NULL
    UNION ALL SELECT '54', 'Ultimazione', '54_Ultimazione', 540,
                     'Certificato di ultimazione',
                     'ULTIMAZ', 'Ultimazione', NULL
    UNION ALL SELECT '56', 'Allacci', '56_Allacci', 560,
                     'Richieste e pratiche di allaccio',
                     'ALLACC', NULL, NULL
    UNION ALL SELECT '57', 'Scia VVF', '57_Scia_VVF', 570,
                     'SCIA e pratiche Vigili del Fuoco',
                     'SCIA, VVF, VIGILI', NULL, NULL
    UNION ALL SELECT '58', 'Doc Tecnica', '58_Doc_Tecnica', 580,
                     'Solo documentazione tecnica: DiCo, as-built',
                     'DICO, ASBUILT, AS BUILT, CONFORMIT, DOCUMENTAZIONE TECN', 'Documentazione', NULL
    UNION ALL SELECT '59', 'Prove Verifiche', '59_Prove_Verifiche', 590,
                     'Prove, controlli in corso di esecuzione e verifiche manuali (es. fatture da liquidare); 20_Controlli resta per i requisiti dell\'affidamento',
                     'CONTROLLI MANUALI, FATTURE DA LIQUIDARE', NULL, NULL
    UNION ALL SELECT '91', 'CRE', '91_CRE', 910,
                     'Certificato di regolare esecuzione',
                     'CRE, REGOLARE ESEC, CERTIFICATO', NULL, NULL
    UNION ALL SELECT '93', 'Reg Esec', '93_Reg_Esec', 930,
                     'Regolare esecuzione in chiusura: atti e documenti collegati',
                     'REGOLARE ESECUZIONE', NULL, NULL
    UNION ALL SELECT '95', 'Collaudo', '95_Collaudo', 950,
                     'Collaudo / verifica di conformità, svincolo cauzione',
                     'COLLAUD, VERIFICA CONFORM', 'Collaudo', 'Verifica conformità'
    UNION ALL SELECT '97', 'Consegna Finale', '97_Consegna_Finale', 970,
                     'Consegna finale all\'impresa di manutenzione: verbale, istruzioni, schede e documenti per la manutenzione',
                     'CONSEGNA FINALE, CONSEGNA IMPRESA MANUTENZIONE, PASSAGGIO MANUTENZIONE', 'Consegna finale', NULL
    UNION ALL SELECT '98', 'Revoca', '98_Revoca', 980,
                     'Revoca o annullamento della procedura',
                     NULL, NULL, NULL
    UNION ALL SELECT '99', 'Archivio', '99_Archivio', 990,
                     'Versioni superate, materiale obsoleto',
                     'ARCHIVIO, OBSOLET, VECCHI, SUPERATO, BOZZE (il prefisso Z_ viene ignorato)', NULL, NULL;

DROP TABLE IF EXISTS tmp_fasi_v04_v06;
CREATE TABLE tmp_fasi_v04_v06 (
    cartella_v04 VARCHAR(200) PRIMARY KEY,
    cartella_v06 VARCHAR(200) NOT NULL,
    codice_v04   CHAR(2) NOT NULL,
    codice_v06   CHAR(2) NOT NULL,
    provvisorio  CHAR(2) NOT NULL   -- codice provvisorio durante lo scambio: 09 -> A9, 45 -> E5
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- stessa collazione della tabella fasi (in produzione fasi è utf8mb4_unicode_ci e il database ha utf8mb4_0900_ai_ci)
SET @sql := CONCAT('ALTER TABLE tmp_fasi_v04_v06 CONVERT TO CHARACTER SET utf8mb4 COLLATE ', @coll_fasi);
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;

INSERT INTO tmp_fasi_v04_v06 (cartella_v04, cartella_v06, codice_v04, codice_v06, provvisorio)
SELECT c.cartella_v04, c.cartella_v06, LEFT(c.cartella_v04, 2), LEFT(c.cartella_v06, 2),
       CONCAT(ELT(LEFT(c.cartella_v04, 1) + 1, 'A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'I', 'J'), SUBSTRING(c.cartella_v04, 2, 1))
FROM (
              SELECT '01_Istruttoria' AS cartella_v04, '01_Istruttoria' AS cartella_v06
    UNION ALL SELECT '02_Normative', '02_Normativa'
    UNION ALL SELECT '03_Invito', '08_Invito'
    UNION ALL SELECT '04_Deroghe', '25_Deroghe'
    UNION ALL SELECT '05_Offerte', '14_Busta_Eco'
    UNION ALL SELECT '07_Controlli', '20_Controlli'
    UNION ALL SELECT '09_Atto', '23_Aggiudicazione'
    UNION ALL SELECT '10_AccessoAtti', '26_Accesso_Atti'
    UNION ALL SELECT '11_Contratto', '29_Contratto'
    UNION ALL SELECT '13_Professionisti', '40_Professionisti'
    UNION ALL SELECT '15_Modifiche', '41_Modifiche'
    UNION ALL SELECT '16_Opzioni', '42_Opzioni'
    UNION ALL SELECT '17_Varianti', '43_Varianti'
    UNION ALL SELECT '18_Moduli', '18_Verbali'
    UNION ALL SELECT '19_Ordini', '44_Ordini'
    UNION ALL SELECT '20_Fatture', '45_Fatture'
    UNION ALL SELECT '21_PFTE', '33_PFTE'
    UNION ALL SELECT '23_Esecutivo', '34_Esecutivo'
    UNION ALL SELECT '25_Verifica', '35_Verifica'
    UNION ALL SELECT '27_Validazione', '36_Validazione'
    UNION ALL SELECT '29_Pareri', '37_Pareri'
    UNION ALL SELECT '41_Consegna', '47_Consegna'
    UNION ALL SELECT '43_Esecuzione', '48_Esecuzione'
    UNION ALL SELECT '45_Contab', '49_Contab'
    UNION ALL SELECT '46_Subaffidamenti', '50_Subaffidamenti'
    UNION ALL SELECT '47_Subappalti', '51_Subappalti'
    UNION ALL SELECT '48_Proroghe', '52_Proroghe'
    UNION ALL SELECT '49_Sospensioni', '53_Sospensioni'
    UNION ALL SELECT '51_Ultimazione', '54_Ultimazione'
    UNION ALL SELECT '53_Allacci', '56_Allacci'
    UNION ALL SELECT '55_SciaVVF', '57_Scia_VVF'
    UNION ALL SELECT '57_DocTecnica', '58_Doc_Tecnica'
    UNION ALL SELECT '59_Controlli', '59_Prove_Verifiche'
    UNION ALL SELECT '91_CRE', '91_CRE'
    UNION ALL SELECT '93_RegEsec', '93_Reg_Esec'
    UNION ALL SELECT '95_Collaudo', '95_Collaudo'
    UNION ALL SELECT '97_ConsegnaFinale', '97_Consegna_Finale'
    UNION ALL SELECT '98_Revoca', '98_Revoca'
    UNION ALL SELECT '99_Archivio', '99_Archivio'
) c;

-- le cartelle con lo stesso nome nella v04 e nella v06 (01_Istruttoria, 91_CRE, 95_Collaudo, 98_Revoca,
-- 99_Archivio) restano dove sono: la loro riga si aggiorna al passo 5
DELETE FROM tmp_fasi_v04_v06 WHERE cartella_v04 = cartella_v06;

-- 2a. fasi v04 al codice provvisorio (riconosciute dal nome della cartella v04, anche se già al codice provvisorio)
UPDATE fasi f JOIN tmp_fasi_v04_v06 c ON f.nome_sottocartella = c.cartella_v04
   SET f.codice = c.provvisorio;

-- enti con fasi v04 ancora da convertire (i passi 3 e 4 agiscono solo per loro)
DROP TABLE IF EXISTS tmp_enti_v04;
CREATE TABLE tmp_enti_v04 (ente_id CHAR(36) PRIMARY KEY) ENGINE=InnoDB;
-- stessa collazione della tabella fasi
SET @sql := CONCAT('ALTER TABLE tmp_enti_v04 CONVERT TO CHARACTER SET utf8mb4 COLLATE ', @coll_fasi);
PREPARE passo FROM @sql; EXECUTE passo; DEALLOCATE PREPARE passo;
INSERT INTO tmp_enti_v04 (ente_id)
SELECT DISTINCT f.ente_id FROM fasi f JOIN tmp_fasi_v04_v06 c ON f.nome_sottocartella = c.cartella_v04;

-- 3. altre righe su un codice v06: codice K0-T9 (23 -> M3) e disattivate
UPDATE fasi f
  JOIN tmp_enti_v04 e ON e.ente_id = f.ente_id
  JOIN tmp_fasi_v06 v ON v.codice = f.codice
   SET f.codice = CONCAT(ELT(LEFT(f.codice, 1) + 1, 'K', 'L', 'M', 'N', 'O', 'P', 'Q', 'R', 'S', 'T'), RIGHT(f.codice, 1)),
       f.attiva = 0
 WHERE f.nome_sottocartella <> v.cartella;

-- 2b. se la fase v06 c'è già (stessa cartella), gli atti della v04 passano a quella e la riga v04 si toglie
UPDATE bozze b
  JOIN fasi f4 ON f4.id = b.fase_id
  JOIN tmp_fasi_v04_v06 c ON f4.nome_sottocartella = c.cartella_v04
  JOIN fasi f6 ON f6.ente_id = f4.ente_id AND f6.codice = c.codice_v06 AND f6.nome_sottocartella = c.cartella_v06
   SET b.fase_id = f6.id;
DELETE f4 FROM fasi f4
  JOIN tmp_fasi_v04_v06 c ON f4.nome_sottocartella = c.cartella_v04
  JOIN fasi f6 ON f6.ente_id = f4.ente_id AND f6.codice = c.codice_v06 AND f6.nome_sottocartella = c.cartella_v06;

-- 4. modelli di atto: classificazione.fasi dai codici v04 ai v06 (gli altri codici restano)
UPDATE modelli_atto m
   SET m.definizione_json = JSON_SET(m.definizione_json, '$.classificazione.fasi', (
         -- collazione esplicita: la colonna di JSON_TABLE prende quella del database, che può essere diversa
         SELECT JSON_ARRAYAGG(COALESCE(c.codice_v06 COLLATE utf8mb4_bin, j.codice COLLATE utf8mb4_bin))
           FROM JSON_TABLE(m.definizione_json, '$.classificazione.fasi[*]' COLUMNS (codice VARCHAR(10) PATH '$')) j
           LEFT JOIN tmp_fasi_v04_v06 c ON c.codice_v04 COLLATE utf8mb4_bin = j.codice COLLATE utf8mb4_bin))
 WHERE m.ente_id IN (SELECT ente_id FROM tmp_enti_v04)
   AND JSON_LENGTH(m.definizione_json, '$.classificazione.fasi') > 0;
-- la riga «fasi: [...]» della classificazione nel sorgente YAML riprende l'elenco dalla definizione già
-- convertita (solo la forma su una riga; rieseguire questo passo non cambia nulla)
UPDATE modelli_atto m
   SET m.sorgente = REGEXP_REPLACE(m.sorgente, '(\n[ ]+fasi:[ ]*)\\[[^\\]\\n]*\\][^\\n]*',
                                   CONCAT('$1', JSON_EXTRACT(m.definizione_json, '$.classificazione.fasi'), '  # fasi v06'))
 WHERE m.ente_id IN (SELECT ente_id FROM tmp_enti_v04)
   AND JSON_LENGTH(m.definizione_json, '$.classificazione.fasi') > 0;

-- 2c. fasi v04 -> fasi v06 sulla stessa riga
UPDATE fasi f
  JOIN tmp_fasi_v04_v06 c ON f.nome_sottocartella = c.cartella_v04
  JOIN tmp_fasi_v06 v ON v.codice = c.codice_v06
   SET f.codice = v.codice, f.nome = v.nome, f.nome_sottocartella = v.cartella, f.descrizione = v.descrizione,
       f.ordine = v.ordine, f.parole_chiave = v.parole_chiave, f.bitrix_lavori = v.bitrix_lavori,
       f.bitrix_servizi = v.bitrix_servizi, f.attiva = 1, f.provvisoria = 0;

-- 5. tutte le fasi v06 per ogni ente: le nuove si inseriscono, le altre si aggiornano
INSERT INTO fasi (id, ente_id, codice, nome, nome_sottocartella, descrizione, parole_chiave, bitrix_lavori,
                  bitrix_servizi, ordine, attiva, provvisoria)
SELECT UUID(), e.id, v.codice, v.nome, v.cartella, v.descrizione, v.parole_chiave, v.bitrix_lavori,
       v.bitrix_servizi, v.ordine, 1, 0
FROM enti e JOIN tmp_fasi_v06 v ON TRUE  -- senza ON, MySQL leggerebbe «ON DUPLICATE» come condizione
ON DUPLICATE KEY UPDATE nome = v.nome, nome_sottocartella = v.cartella, descrizione = v.descrizione,
    parole_chiave = v.parole_chiave, bitrix_lavori = v.bitrix_lavori, bitrix_servizi = v.bitrix_servizi,
    ordine = v.ordine, attiva = 1, provvisoria = 0;

DROP TABLE IF EXISTS tmp_enti_v04;
DROP TABLE IF EXISTS tmp_fasi_v04_v06;
DROP TABLE IF EXISTS tmp_fasi_v06;

-- Verifica: 52 fasi v06 attive per ente: affidamento 21, progettazione 7, esecuzione 18, chiusura 5, archivio 1
-- (più le eventuali fasi aggiunte a mano su codici liberi, contate nel loro gruppo o in «altre»)
SELECT ente_id,
       SUM(attiva AND codice BETWEEN '00' AND '29') AS affidamento,
       SUM(attiva AND codice BETWEEN '30' AND '39') AS progettazione,
       SUM(attiva AND codice BETWEEN '40' AND '60') AS esecuzione,
       SUM(attiva AND codice BETWEEN '61' AND '90') AS altre,
       SUM(attiva AND codice BETWEEN '91' AND '98') AS chiusura,
       SUM(attiva AND codice = '99') AS archivio,
       SUM(attiva) AS attive, SUM(NOT attiva) AS disattivate
FROM fasi GROUP BY ente_id;
