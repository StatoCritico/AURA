-- AURA - Atti: fasi del contratto (progettazione/aura_atti.md).
-- Ogni contratto ha nell'archivio CONTRATTI una cartella con le sottocartelle di fase numerate
-- 01-99 (es. "01 Programmazione"). La tabella dice codice, nome e nome della sottocartella:
-- l'atto creato per un contratto e una fase si salva in <cartella del contratto>/<sottocartella>.
-- Le fasi si gestiscono in Atti -> Fasi (amministratore); gli altri le vedono.
--
-- ELENCO PROVVISORIO: le righe inserite qui sotto (provvisoria = 1) sono una proposta sul ciclo
-- di un appalto pubblico secondo il D.Lgs. 36/2023, in attesa dell'elenco reale dell'ufficio
-- tecnico. Si correggono dall'app; la prima modifica di una riga la rende definitiva.
--
-- Tabella nuova, nessun dato esistente toccato: si può rilanciare (le fasi già presenti non
-- vengono reinserite).

CREATE TABLE IF NOT EXISTS fasi (
    id                 CHAR(36) PRIMARY KEY,
    ente_id            CHAR(36) NOT NULL,
    codice             CHAR(2) NOT NULL,               -- 01-99
    nome               VARCHAR(150) NOT NULL,
    nome_sottocartella VARCHAR(200) NOT NULL,          -- es. "01 Programmazione"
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

-- Elenco provvisorio, per ogni ente che non ha ancora fasi
INSERT INTO fasi (id, ente_id, codice, nome, nome_sottocartella, descrizione, ordine, attiva, provvisoria)
SELECT UUID(), e.id, f.codice, f.nome, CONCAT(f.codice, ' ', f.nome), f.descrizione, f.ordine, 1, 1
FROM enti e
JOIN (
              SELECT '01' AS codice, 'Programmazione' AS nome, 10 AS ordine,
                     'Programma triennale dei lavori e degli acquisti, piano investimenti, DOCFAP (art. 37, allegato I.5)' AS descrizione
    UNION ALL SELECT '02', 'Nomine', 20, 'Nomina del RUP e dei responsabili di fase, gruppo di lavoro, incentivi (artt. 15 e 45, allegato I.2)'
    UNION ALL SELECT '03', 'Progettazione', 30, 'Incarichi di progettazione, progetto di fattibilità tecnico-economica ed esecutivo (art. 41, allegato I.7)'
    UNION ALL SELECT '04', 'Verifica e approvazione progetto', 40, 'Verifica e validazione (art. 42), pareri, approvazione del progetto e del quadro economico'
    UNION ALL SELECT '05', 'Affidamento', 50, 'Decisione di contrarre, procedura di scelta del contraente, offerte, verbali (artt. 17, 50, 71-76)'
    UNION ALL SELECT '06', 'Aggiudicazione', 60, 'Proposta di aggiudicazione, verifica dei requisiti, aggiudicazione ed efficacia (art. 17, commi 5 e 6)'
    UNION ALL SELECT '07', 'Contratto', 70, 'Garanzie, polizze, stipula del contratto (artt. 18, 53, 117)'
    UNION ALL SELECT '08', 'Sicurezza', 80, 'Coordinatori, PSC, POS, notifica preliminare, DUVRI (D.Lgs. 81/2008)'
    UNION ALL SELECT '09', 'Esecuzione', 90, 'Consegna dei lavori o avvio dell\'esecuzione, ordini di servizio, sospensioni e riprese, subappalti (artt. 114-121)'
    UNION ALL SELECT '10', 'Contabilità e pagamenti', 100, 'Anticipazione, stati di avanzamento, certificati di pagamento, liquidazioni (art. 125, allegato II.14)'
    UNION ALL SELECT '11', 'Varianti e modifiche', 110, 'Modifiche del contratto in corso di esecuzione, perizie di variante (art. 120)'
    UNION ALL SELECT '12', 'Collaudo e verifica di conformità', 120, 'Fine lavori, certificato di regolare esecuzione o collaudo, verifica di conformità (art. 116, allegato II.14)'
    UNION ALL SELECT '13', 'Chiusura', 130, 'Rata di saldo, svincolo delle garanzie, conto finale, archiviazione'
    UNION ALL SELECT '14', 'Contenzioso e riserve', 140, 'Riserve, accordo bonario, penali, risoluzione, contenzioso (artt. 122, 126, 210, 212)'
    UNION ALL SELECT '99', 'Varie', 990, 'Corrispondenza e documenti non attribuibili alle altre fasi'
) f
WHERE NOT EXISTS (SELECT 1 FROM fasi x WHERE x.ente_id = e.id);

-- Verifica: le fasi di ogni ente
SELECT ente_id, COUNT(*) AS fasi, SUM(provvisoria) AS provvisorie FROM fasi GROUP BY ente_id;
