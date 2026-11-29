-- AURA - Atti: fasi del contratto (progettazione/aura_atti.md).
-- Ogni contratto ha nell'archivio CONTRATTI una cartella (contratti.percorso_cartella di NocoBase:
-- CONTRATTI\AA\X\AAXNN_SIGLA_OggettoBreve) con le cartelle di fase delle regole v03
-- (12_CONTRATTI/regole_cartelle_contratti_v03.md, D74 e fasi aggiunte il 24/10/2026): codice,
-- nome e nome della cartella (es. "09_Atto"). L'atto creato per un contratto e una fase si salva
-- in <radice CONTRATTI>/<percorso_cartella>/<NN_Fase>.
-- Le fasi si gestiscono in Atti -> Fasi (amministratore); gli altri le vedono.
--
-- Tabella nuova, nessun dato esistente toccato: si può rilanciare (le fasi già presenti non
-- vengono reinserite). Le installazioni che avevano l'elenco provvisorio lo sostituiscono con
-- 0062_fasi_v03.sql.

CREATE TABLE IF NOT EXISTS fasi (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    codice             CHAR(2) NOT NULL,               -- 01-99
    nome               VARCHAR(150) NOT NULL,
    nome_sottocartella VARCHAR(200) NOT NULL,          -- es. "09_Atto"
    descrizione        TEXT,
    ordine             INT NOT NULL DEFAULT 0,
    attiva             TINYINT(1) NOT NULL DEFAULT 1,
    provvisoria        TINYINT(1) NOT NULL DEFAULT 0,  -- proposta iniziale da confermare
    created_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at         TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_fasi_codice (ente_id, codice),
    KEY ix_fasi_ordine (ente_id, ordine),
    FOREIGN KEY (ente_id) REFERENCES enti(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Cartelle di fase delle regole v03, per ogni ente che non ha ancora fasi
INSERT INTO fasi (id, ente_id, codice, nome, nome_sottocartella, descrizione, ordine, attiva, provvisoria)
SELECT UUID(), e.id, f.codice, f.nome, CONCAT(f.codice, '_', f.nome), f.descrizione, f.ordine, 1, 0
FROM enti e
JOIN (
              SELECT '01' AS codice, 'Istruttoria' AS nome, 10 AS ordine,
                     'Scheda istruttoria, dichiarazioni RUP/DEC (conflitto d\'interessi), CSA, disciplinare, elaborati progettuali posti a base dell\'affidamento' AS descrizione
    UNION ALL SELECT '02', 'Normative', 20, 'Normativa, circolari, esempi di atti riferiti al contratto'
    UNION ALL SELECT '03', 'Invito', 30, 'Lettera/mail d\'invito, richiesta di preventivo, disponibilità, busta amministrativa dell\'operatore (DGUE, dichiarazioni, patto di integrità, tracciabilità)'
    UNION ALL SELECT '04', 'Deroghe', 40, 'Richieste e autorizzazioni di deroga'
    UNION ALL SELECT '05', 'Offerte', 50, 'Offerte e preventivi ricevuti; se più d\'una, una sottocartella per offerente'
    UNION ALL SELECT '07', 'Controlli', 70, 'Controlli dei requisiti presso altri enti: casellario, DURC, Agenzia delle Entrate, casse previdenziali, ANAC, visura camerale'
    UNION ALL SELECT '09', 'Atto', 90, 'Atto di affidamento: determina, provvedimento, delibera, decreto'
    UNION ALL SELECT '11', 'Contratto', 110, 'Contratto/lettera contratto, cauzione, polizze'
    UNION ALL SELECT '13', 'Professionisti', 130, 'Riferimenti a progettista, CSE, DL, collaudatore ecc. (solo lavori)'
    UNION ALL SELECT '15', 'Modifiche', 150, 'Modifiche contrattuali'
    UNION ALL SELECT '16', 'Opzioni', 160, 'Attivazione di opzioni e integrazioni previste dal contratto'
    UNION ALL SELECT '17', 'Varianti', 170, 'Varianti'
    UNION ALL SELECT '18', 'Moduli', 180, 'Modulistica specifica del contratto (es. modulistica delle utenze)'
    UNION ALL SELECT '19', 'Ordini', 190, 'Ordinativi aggiuntivi (es. ordini integrativi sotto una convenzione)'
    UNION ALL SELECT '20', 'Fatture', 200, 'Fatture e pagamenti del contratto (per i lavori la contabilità resta in 45_Contab)'
    UNION ALL SELECT '21', 'PFTE', 210, 'Progetto di fattibilità tecnico-economica (anche preliminare e definitivo dei codici precedenti)'
    UNION ALL SELECT '23', 'Esecutivo', 230, 'Progetto esecutivo'
    UNION ALL SELECT '25', 'Verifica', 250, 'Verifica del progetto (rapporti di verifica, controdeduzioni)'
    UNION ALL SELECT '27', 'Validazione', 270, 'Validazione del progetto'
    UNION ALL SELECT '29', 'Pareri', 290, 'Pareri di enti'
    UNION ALL SELECT '41', 'Consegna', 410, 'Verbale di consegna lavori / avvio'
    UNION ALL SELECT '43', 'Esecuzione', 430, 'Ordini di servizio, corrispondenza, verbali, documenti di esecuzione'
    UNION ALL SELECT '45', 'Contab', 450, 'Contabilità: certificati di pagamento, SAL, fatture'
    UNION ALL SELECT '47', 'Subappalti', 470, 'Subappalti e subaffidamenti'
    UNION ALL SELECT '48', 'Proroghe', 480, 'Proroghe dei termini'
    UNION ALL SELECT '49', 'Sospensioni', 490, 'Verbali di sospensione e ripresa'
    UNION ALL SELECT '51', 'Ultimazione', 510, 'Certificato di ultimazione'
    UNION ALL SELECT '53', 'Allacci', 530, 'Richieste e pratiche di allaccio'
    UNION ALL SELECT '55', 'SciaVVF', 550, 'SCIA e pratiche Vigili del Fuoco'
    UNION ALL SELECT '57', 'DocTecnica', 570, 'Solo documentazione tecnica: DiCo, as-built'
    UNION ALL SELECT '59', 'Controlli', 590, 'Controlli in corso di esecuzione e verifiche manuali (es. fatture da liquidare)'
    UNION ALL SELECT '91', 'CRE', 910, 'Certificato di regolare esecuzione'
    UNION ALL SELECT '93', 'RegEsec', 930, 'Regolare esecuzione in chiusura: atti e documenti collegati'
    UNION ALL SELECT '95', 'Collaudo', 950, 'Collaudo / verifica di conformità, svincolo cauzione'
    UNION ALL SELECT '97', 'ConsegnaFinale', 970, 'Consegna finale all\'impresa di manutenzione: verbale, istruzioni, schede e documenti per la manutenzione'
    UNION ALL SELECT '98', 'Revoca', 980, 'Revoca o annullamento della procedura'
    UNION ALL SELECT '99', 'Archivio', 990, 'Versioni superate, materiale obsoleto'
) f
WHERE NOT EXISTS (SELECT 1 FROM fasi x WHERE x.ente_id = e.id);

-- Verifica: le fasi di ogni ente
SELECT ente_id, COUNT(*) AS fasi, SUM(provvisoria) AS provvisorie FROM fasi GROUP BY ente_id;
