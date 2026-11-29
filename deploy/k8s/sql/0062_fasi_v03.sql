-- AURA - Atti: le fasi diventano le cartelle di fase delle regole v03 (12_CONTRATTI/
-- regole_cartelle_contratti_v03.md, confermate dall'utente come struttura di AURA), al posto
-- dell'elenco provvisorio inserito dalla prima versione di 0060_fasi.sql.
--
-- 1. le fasi provvisorie mai usate da un atto si cancellano; quelle usate restano, disattivate
--    (gli atti conservano la fase e la cartella in cui sono stati salvati);
-- 2. si inseriscono le fasi v03 che mancano (stesso codice: la riga esistente si aggiorna).
-- Si può rilanciare.

DELETE f FROM fasi f
 WHERE f.provvisoria = 1 AND NOT EXISTS (SELECT 1 FROM bozze b WHERE b.fase_id = f.id);
UPDATE fasi SET attiva = 0 WHERE provvisoria = 1;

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
) f ON TRUE  -- tutte le fasi per ogni ente (senza ON, MySQL leggerebbe «ON DUPLICATE» come condizione)
ON DUPLICATE KEY UPDATE nome = f.nome, nome_sottocartella = CONCAT(f.codice, '_', f.nome),
    descrizione = f.descrizione, ordine = f.ordine, attiva = 1, provvisoria = 0;

-- Verifica: 37 fasi v03 attive per ente
SELECT ente_id, SUM(attiva) AS attive, SUM(provvisoria) AS provvisorie FROM fasi GROUP BY ente_id;
