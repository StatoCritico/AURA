-- AURA – Prevenzione incendi e permessi personali (21/12/2026, migrazione 0132).
--
-- 1. sedi: dati antincendio (facoltativi, vuoti): altezza_ai (altezza antincendio, m), quota_min_piani (m, negativa
--    con gli interrati), max_comparto (compartimento più grande, m2), irai_full (rivelazione incendi in tutti i
--    locali), scale_protette, posti_letto, num_pos (n. di posizione nel registro del Comando provinciale VVF),
--    pi_regola_tecnica, pi_piano_2015, pi_fase_2015, pi_cartella. Servono alla squadra antincendio delle strutture
--    sanitarie (D.M. 19/3/2015, Titolo V) e alle classi della RTV V.11.
-- 2. pi_attivita: archivio delle attività soggette dell'Allegato I del D.P.R. 151/2011 (una riga per sottoclasse,
--    es. 68.3.B; testo dell'Allegato I da Normattiva), con in_evidenza e rinnovo_anni (5; 10 per 6, 7, 8, 64, 71,
--    72, 77). Righe inserite solo se mancano (INSERT IGNORE sul codice). In evidenza all'inizio (scelta dell'ufficio):
--    68, 5, 49, 74, 34, 71, 72, 75; poi le sceglie l'amministratore.
-- 3. sedi_attivita_pi: attività soggette delle sedi (padiglione facoltativo), tipo di permesso SCIA/DIA/CPI,
--    riferimenti, data SCIA, ultimo e prossimo rinnovo.
-- 4. pi_pratiche: storico delle pratiche di ogni attività della sede (sottoclasse e categoria di allora).
-- 5. pi_fasi_2015: scadenze del piano di adeguamento del D.M. 19/3/2015 (proroga L. 152/2026), modificabili.
-- 6. utente_voci: permessi personali degli utenti sulle voci del menu (Amministrazione → Gruppi → Singoli utenti);
--    nessuna riga = «da gruppo».
-- Tutto rieseguibile: colonne e tabelle si aggiungono solo se mancano, nessun dato esistente cambia.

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

DROP PROCEDURE IF EXISTS aura_aggiungi_colonna;
DELIMITER $$
CREATE PROCEDURE aura_aggiungi_colonna(IN tabella VARCHAR(64), IN colonna VARCHAR(64), IN definizione VARCHAR(500))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND COLUMN_NAME = colonna) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD COLUMN ', colonna, ' ', definizione);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;

-- 1. sedi
CALL aura_aggiungi_colonna('sedi', 'altezza_ai', 'DECIMAL(6,2) NULL COMMENT ''Altezza antincendio (m); 0 = monopiano''');
CALL aura_aggiungi_colonna('sedi', 'quota_min_piani', 'DECIMAL(6,2) NULL COMMENT ''Quota del piano piu basso (m), negativa con interrati''');
CALL aura_aggiungi_colonna('sedi', 'max_comparto', 'DECIMAL(10,2) NULL COMMENT ''Compartimento antincendio piu grande (m2)''');
CALL aura_aggiungi_colonna('sedi', 'irai_full', 'TINYINT(1) NULL COMMENT ''Rivelazione incendi estesa a tutti i locali''');
CALL aura_aggiungi_colonna('sedi', 'scale_protette', 'TINYINT(1) NULL COMMENT ''Scale almeno protette''');
CALL aura_aggiungi_colonna('sedi', 'posti_letto', 'INT NULL COMMENT ''Posti letto totali della struttura''');
CALL aura_aggiungi_colonna('sedi', 'num_pos', 'VARCHAR(30) NULL COMMENT ''Numero di posizione nel registro del Comando provinciale VVF''');
CALL aura_aggiungi_colonna('sedi', 'pi_regola_tecnica', 'VARCHAR(20) NULL COMMENT ''DM 18/9/2002, RTV V.11, altra, nessuna''');
CALL aura_aggiungi_colonna('sedi', 'pi_piano_2015', 'TINYINT(1) NULL COMMENT ''Aderito al piano di adeguamento del DM 19/3/2015''');
CALL aura_aggiungi_colonna('sedi', 'pi_fase_2015', 'VARCHAR(1) NULL COMMENT ''Ultima fase del piano completata (a-e)''');
CALL aura_aggiungi_colonna('sedi', 'pi_cartella', 'VARCHAR(255) NULL COMMENT ''Cartella della pratica VVF''');
DROP PROCEDURE aura_aggiungi_colonna;

-- 2. archivio delle attività soggette
CREATE TABLE IF NOT EXISTS pi_attivita (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  codice VARCHAR(10) NOT NULL COMMENT 'N.s.C: attivita, sottoclasse, categoria (es. 68.3.B)',
  numero SMALLINT NOT NULL,
  sottoclasse SMALLINT NOT NULL,
  categoria CHAR(1) NOT NULL,
  descrizione TEXT NOT NULL COMMENT 'Attivita (Allegato I DPR 151/2011)',
  soglia TEXT NULL COMMENT 'Soglia della categoria (Allegato I)',
  rinnovo_anni SMALLINT NOT NULL DEFAULT 5,
  in_evidenza TINYINT(1) NOT NULL DEFAULT 0,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_pi_attivita_codice (codice),
  KEY ix_pi_attivita_numero (numero)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Attivita soggette ai controlli di prevenzione incendi (Allegato I DPR 151/2011). [AURA 0132]';

INSERT IGNORE INTO pi_attivita (codice, numero, sottoclasse, categoria, descrizione, soglia, rinnovo_anni, in_evidenza, origine) VALUES
  ('1.1.C', 1, 1, 'C', 'Stabilimenti ed impianti ove si producono e/o impiegano gas infiammabili e/o comburenti con quantità globali in ciclo superiori a 25 Nm3/h.', 'Tutti', 5, 0, 'import'),
  ('2.1.B', 2, 1, 'B', 'Impianti di compressione o di decompressione dei gas infiammabili e/o comburenti con potenzialità superiore a 50 Nm3/h, con esclusione dei sistemi di riduzione del gas naturale inseriti nelle reti di distribuzione con pressione di esercizio non superiore a 0,5 MPa', 'Cabine di decompressione del gas naturale fino a 2,4 MPa', 5, 0, 'import'),
  ('2.2.C', 2, 2, 'C', 'Impianti di compressione o di decompressione dei gas infiammabili e/o comburenti con potenzialità superiore a 50 Nm3/h, con esclusione dei sistemi di riduzione del gas naturale inseriti nelle reti di distribuzione con pressione di esercizio non superiore a 0,5 MPa', 'tutti gli altri casi', 5, 0, 'import'),
  ('3.1.B', 3, 1, 'B', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'rivendite, depositi fino a 10 m3 rivendite, depositi di GPL oltre 300 kg e fino a 1.000 kg, depositi di gas infiammabili diversi dal GPL fino a 1.000 kg', 5, 0, 'import'),
  ('3.2.B', 3, 2, 'B', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'rivendite, depositi fino a 10 m3 rivendite, depositi di GPL oltre 300 kg e fino a 1.000 kg, depositi di gas infiammabili diversi dal GPL fino a 1.000 kg', 5, 0, 'import'),
  ('3.3.C', 3, 3, 'C', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'Impianti di riempimento, depositi oltre 10 m3 Impianti di riempimento, depositi oltre 1.000 kg', 5, 0, 'import'),
  ('3.4.C', 3, 4, 'C', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'Impianti di riempimento, depositi oltre 10 m3 Impianti di riempimento, depositi oltre 1.000 kg', 5, 0, 'import'),
  ('3.5.A', 3, 5, 'A', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'Depositi di GPL fino a 300 kg', 5, 0, 'import'),
  ('3.6.B', 3, 6, 'B', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'rivendite, depositi fino a 10 m3 rivendite, depositi di GPL oltre 300 kg e fino a 1.000 kg, depositi di gas infiammabili diversi dal GPL fino a 1.000 kg', 5, 0, 'import'),
  ('3.7.B', 3, 7, 'B', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'rivendite, depositi fino a 10 m3 rivendite, depositi di GPL oltre 300 kg e fino a 1.000 kg, depositi di gas infiammabili diversi dal GPL fino a 1.000 kg', 5, 0, 'import'),
  ('3.8.B', 3, 8, 'B', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'rivendite, depositi fino a 10 m3 rivendite, depositi di GPL oltre 300 kg e fino a 1.000 kg, depositi di gas infiammabili diversi dal GPL fino a 1.000 kg', 5, 0, 'import'),
  ('3.9.C', 3, 9, 'C', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'Impianti di riempimento, depositi oltre 10 m3 Impianti di riempimento, depositi oltre 1.000 kg', 5, 0, 'import'),
  ('3.10.C', 3, 10, 'C', 'Impianti di riempimento, depositi, rivendite di gas infiammabili in recipienti mobili: a) compressi con capacità geometrica complessiva superiore o uguale a 0,75 m3: b) disciolti o liquefatti per quantitativi in massa complessivi superiori o uguali a 75 kg:', 'Impianti di riempimento, depositi oltre 10 m3 Impianti di riempimento, depositi oltre 1.000 kg', 5, 0, 'import'),
  ('4.1.B', 4, 1, 'B', 'Depositi di gas infiammabili in serbatoi fissi: a) compressi per capacità geometrica complessiva superiore o uguale a 0, 75 m3: b) disciolti o liquefatti per capacità geometrica complessiva superiore o uguale a 0,3 m3', 'fino a 2 m3 -Depositi di gas diversi dal GPL fino a 5 m3 -Depositi di GPL da 5 m3 fino a 13 m3', 5, 0, 'import'),
  ('4.2.C', 4, 2, 'C', 'Depositi di gas infiammabili in serbatoi fissi: a) compressi per capacità geometrica complessiva superiore o uguale a 0, 75 m3: b) disciolti o liquefatti per capacità geometrica complessiva superiore o uguale a 0,3 m3', 'oltre i 2 m3 -Depositi di gas diversi dal GPL oltre i 5 m3 -Depositi di GPL oltre i 13 m3', 5, 0, 'import'),
  ('4.3.A', 4, 3, 'A', 'Depositi di gas infiammabili in serbatoi fissi: a) compressi per capacità geometrica complessiva superiore o uguale a 0, 75 m3: b) disciolti o liquefatti per capacità geometrica complessiva superiore o uguale a 0,3 m3', '-Depositi di GPL fino a 5 m3', 5, 0, 'import'),
  ('4.4.B', 4, 4, 'B', 'Depositi di gas infiammabili in serbatoi fissi: a) compressi per capacità geometrica complessiva superiore o uguale a 0, 75 m3: b) disciolti o liquefatti per capacità geometrica complessiva superiore o uguale a 0,3 m3', 'fino a 2 m3 -Depositi di gas diversi dal GPL fino a 5 m3 -Depositi di GPL da 5 m3 fino a 13 m3', 5, 0, 'import'),
  ('4.5.B', 4, 5, 'B', 'Depositi di gas infiammabili in serbatoi fissi: a) compressi per capacità geometrica complessiva superiore o uguale a 0, 75 m3: b) disciolti o liquefatti per capacità geometrica complessiva superiore o uguale a 0,3 m3', 'fino a 2 m3 -Depositi di gas diversi dal GPL fino a 5 m3 -Depositi di GPL da 5 m3 fino a 13 m3', 5, 0, 'import'),
  ('4.6.C', 4, 6, 'C', 'Depositi di gas infiammabili in serbatoi fissi: a) compressi per capacità geometrica complessiva superiore o uguale a 0, 75 m3: b) disciolti o liquefatti per capacità geometrica complessiva superiore o uguale a 0,3 m3', 'oltre i 2 m3 -Depositi di gas diversi dal GPL oltre i 5 m3 -Depositi di GPL oltre i 13 m3', 5, 0, 'import'),
  ('4.7.C', 4, 7, 'C', 'Depositi di gas infiammabili in serbatoi fissi: a) compressi per capacità geometrica complessiva superiore o uguale a 0, 75 m3: b) disciolti o liquefatti per capacità geometrica complessiva superiore o uguale a 0,3 m3', 'oltre i 2 m3 -Depositi di gas diversi dal GPL oltre i 5 m3 -Depositi di GPL oltre i 13 m3', 5, 0, 'import'),
  ('5.1.B', 5, 1, 'B', 'Depositi di gas comburenti compressi e/o liquefatti in serbatoi fissi e/o recipienti mobili per capacità geometrica complessiva superiore o uguale a 3 m3:', 'fino a 10 m3', 5, 1, 'import'),
  ('5.2.C', 5, 2, 'C', 'Depositi di gas comburenti compressi e/o liquefatti in serbatoi fissi e/o recipienti mobili per capacità geometrica complessiva superiore o uguale a 3 m3:', 'oltre i 10 m3', 5, 1, 'import'),
  ('6.1.A', 6, 1, 'A', 'Reti di trasporto e di distribuzione di gas infiammabili, compresi quelli di origine petrolifera o chimica, con esclusione delle reti di distribuzione e dei relativi impianti con pressione di esercizio non superiore a 0,5 MPa', 'fino a 2,4 MPa limitatamente alle opere e gli impianti di trasporto di gas naturale con densità non superiore a 0,8.', 10, 0, 'import'),
  ('6.2.B', 6, 2, 'B', 'Reti di trasporto e di distribuzione di gas infiammabili, compresi quelli di origine petrolifera o chimica, con esclusione delle reti di distribuzione e dei relativi impianti con pressione di esercizio non superiore a 0,5 MPa', 'oltre 2,4 MPa', 10, 0, 'import'),
  ('7.1.C', 7, 1, 'C', 'Centrali di produzione di idrocarburi liquidi e gassosi e di stoccaggio sotterraneo di gas naturale, piattaforme fisse e strutture fisse assimilabili, di perforazione e/o produzione di idrocarburi di cui al decreto del Presidente della Repubblica 24 maggio 1979, n. 886 ed al decreto legislativo 25 novembre 1996, n. 624', 'Tutti', 10, 0, 'import'),
  ('8.1.B', 8, 1, 'B', 'Oleodotti con diametro superiore a 100 mm', 'tutti', 10, 0, 'import'),
  ('9.1.B', 9, 1, 'B', 'Officine e laboratori con saldatura e taglio dei metalli utilizzanti gas infiammabili e/o comburenti, con oltre 5 addetti alla mansione specifica di saldatura o taglio.', 'fino a 10 addetti alla mansione specifica di saldatura o taglio.', 5, 0, 'import'),
  ('9.2.C', 9, 2, 'C', 'Officine e laboratori con saldatura e taglio dei metalli utilizzanti gas infiammabili e/o comburenti, con oltre 5 addetti alla mansione specifica di saldatura o taglio.', 'oltre 10 addetti alla mansione specifica di saldatura o taglio.', 5, 0, 'import'),
  ('10.1.B', 10, 1, 'B', 'Stabilimenti ed impianti ove si producono e/o impiegano, liquidi infiammabili e/o combustibili con punto di infiammabilità fino a 125 °C, con quantitativi globali in ciclo e/o in deposito superiori a 1 m3', 'fino a 50 m3', 5, 0, 'import'),
  ('10.2.C', 10, 2, 'C', 'Stabilimenti ed impianti ove si producono e/o impiegano, liquidi infiammabili e/o combustibili con punto di infiammabilità fino a 125 °C, con quantitativi globali in ciclo e/o in deposito superiori a 1 m3', 'oltre 50 m3', 5, 0, 'import'),
  ('11.1.B', 11, 1, 'B', 'Stabilimenti ed impianti per la preparazione di oli lubrificanti, oli diatermici e simili, con punto di infiammabilità superiore a 125 °C, con quantitativi globali in ciclo e/o in deposito superiori a 5 m3.', 'fino a 100 m3', 5, 0, 'import'),
  ('11.2.C', 11, 2, 'C', 'Stabilimenti ed impianti per la preparazione di oli lubrificanti, oli diatermici e simili, con punto di infiammabilità superiore a 125 °C, con quantitativi globali in ciclo e/o in deposito superiori a 5 m3.', 'oltre 100 m3', 5, 0, 'import'),
  ('12.1.A', 12, 1, 'A', 'Depositi e/o rivendite di liquidi infiammabili e/o combustibili e/o oli lubrificanti, diatermici, di qualsiasi derivazione, di capacità geometrica complessiva superiore a 1 m3', 'liquidi con punto di infiammabilità superiore a 65 °C per capacità geometrica complessiva compresa da 1 m3 a 9 m3', 5, 0, 'import'),
  ('12.2.B', 12, 2, 'B', 'Depositi e/o rivendite di liquidi infiammabili e/o combustibili e/o oli lubrificanti, diatermici, di qualsiasi derivazione, di capacità geometrica complessiva superiore a 1 m3', 'liquidi infiammabili e/o combustibili e/o lubrificanti e/o oli diatermici di qualsiasi derivazione per capacità geometrica complessiva compresa da 1 m3 a 50 m3, ad eccezione di quelli indicati nella colonna A)', 5, 0, 'import'),
  ('12.3.C', 12, 3, 'C', 'Depositi e/o rivendite di liquidi infiammabili e/o combustibili e/o oli lubrificanti, diatermici, di qualsiasi derivazione, di capacità geometrica complessiva superiore a 1 m3', 'liquidi infiammabili e/o combustibili e/o lubrificanti e/o oli diatermici di qualsiasi derivazione per capacità geometrica complessiva superiore a 50 m3', 5, 0, 'import'),
  ('13.1.A', 13, 1, 'A', 'Impianti fissi di distribuzione carburanti per l''autotrazione, la nautica e l''aeronautica; contenitori -distributori rimovibili di carburanti liquidi. a) Impianti di distribuzione carburanti liquidi b) Impianti fissi di distribuzione carburanti gassosi e di tipo misto (liquidi e gassosi)', 'Contenitori distributori rimovibili e non di carburanti liquidi fino a 9 mc con punto di infiammabilità superiore a 65 °C', 5, 0, 'import'),
  ('13.2.B', 13, 2, 'B', 'Impianti fissi di distribuzione carburanti per l''autotrazione, la nautica e l''aeronautica; contenitori -distributori rimovibili di carburanti liquidi. a) Impianti di distribuzione carburanti liquidi b) Impianti fissi di distribuzione carburanti gassosi e di tipo misto (liquidi e gassosi)', 'Solo liquidi combustibili', 5, 0, 'import'),
  ('13.3.C', 13, 3, 'C', 'Impianti fissi di distribuzione carburanti per l''autotrazione, la nautica e l''aeronautica; contenitori -distributori rimovibili di carburanti liquidi. a) Impianti di distribuzione carburanti liquidi b) Impianti fissi di distribuzione carburanti gassosi e di tipo misto (liquidi e gassosi)', 'tutti gli altri tutti', 5, 0, 'import'),
  ('13.4.C', 13, 4, 'C', 'Impianti fissi di distribuzione carburanti per l''autotrazione, la nautica e l''aeronautica; contenitori -distributori rimovibili di carburanti liquidi. a) Impianti di distribuzione carburanti liquidi b) Impianti fissi di distribuzione carburanti gassosi e di tipo misto (liquidi e gassosi)', 'tutti gli altri tutti', 5, 0, 'import'),
  ('14.1.B', 14, 1, 'B', 'Officine o laboratori per la verniciatura con vernici infiammabili e/o combustibili con oltre 5 addetti.', 'fino a 25 addetti', 5, 0, 'import'),
  ('14.2.C', 14, 2, 'C', 'Officine o laboratori per la verniciatura con vernici infiammabili e/o combustibili con oltre 5 addetti.', 'oltre 25 addetti', 5, 0, 'import'),
  ('15.1.A', 15, 1, 'A', 'Depositi e/o rivendite di alcoli con concentrazione superiore al 60% in volume di capacità geometrica superiore a 1 m3', 'fino a 10 m3', 5, 0, 'import'),
  ('15.2.B', 15, 2, 'B', 'Depositi e/o rivendite di alcoli con concentrazione superiore al 60% in volume di capacità geometrica superiore a 1 m3', 'oltre 10 m3 e fino a 50 m3', 5, 0, 'import'),
  ('15.3.C', 15, 3, 'C', 'Depositi e/o rivendite di alcoli con concentrazione superiore al 60% in volume di capacità geometrica superiore a 1 m3', 'oltre 50 m3', 5, 0, 'import'),
  ('16.1.C', 16, 1, 'C', 'Stabilimenti di estrazione con solventi infiammabili e raffinazione di oli e grassi vegetali ed animali, con quantitativi globali di solventi in ciclo e/o in deposito superiori a 0,5 m3', 'tutti', 5, 0, 'import'),
  ('17.1.C', 17, 1, 'C', 'Stabilimenti ed impianti ove si producono, impiegano o detengono sostanze esplodenti classificate come tali dal regolamento di esecuzione del testo unico delle leggi di pubblica sicurezza approvato con regio decreto 6 maggio 1940, n. 635, e successive modificazioni ed integrazioni.', 'tutti', 5, 0, 'import'),
  ('18.1.B', 18, 1, 'B', 'Esercizi di minuta vendita e/o depositi di sostanze esplodenti classificate come tali dal regolamento di esecuzione del testo unico delle leggi di pubblica sicurezza approvato con regio decreto 6 maggio 1940, n. 635, e successive modificazioni ed integrazioni. Esercizi di vendita di artifici pirotecnici declassificati in "libera vendita" con quantitativi complessivi in vendita e/o deposito superiori a 500 kg, comprensivi degli imballaggi.', 'Esercizi di vendita di artifici pirotecnici declassificati in "libera vendita"', 5, 0, 'import'),
  ('18.2.C', 18, 2, 'C', 'Esercizi di minuta vendita e/o depositi di sostanze esplodenti classificate come tali dal regolamento di esecuzione del testo unico delle leggi di pubblica sicurezza approvato con regio decreto 6 maggio 1940, n. 635, e successive modificazioni ed integrazioni. Esercizi di vendita di artifici pirotecnici declassificati in "libera vendita" con quantitativi complessivi in vendita e/o deposito superiori a 500 kg, comprensivi degli imballaggi.', 'Esercizi di minuta vendita di sostanze esplodenti classificate come tali dal regolamento di esecuzione del testo unico delle leggi di pubblica sicurezza approvato con regio decreto 6 maggio 1940, n. 635, e successive modificazioni ed integrazioni."', 5, 0, 'import'),
  ('19.1.C', 19, 1, 'C', 'Stabilimenti ed impianti ove si producono, impiegano o detengono sostanze instabili che possono dar luogo da sole a reazioni pericolose in presenza o non di catalizzatori ivi compresi i perossidi organici', 'tutti', 5, 0, 'import'),
  ('20.1.C', 20, 1, 'C', 'Stabilimenti ed impianti ove si producono, impiegano o detengono nitrati di ammonio, di metalli alcalini e alcolino-terrosi, nitrato di piombo e perossidi inorganici', 'tutti', 5, 0, 'import'),
  ('21.1.C', 21, 1, 'C', 'Stabilimenti ed impianti ove si producono, impiegano o detengono sostanze soggette all''accensione spontanea e/o sostanze che a contatto con l''acqua sviluppano gas infiammabili.', 'tutti', 5, 0, 'import'),
  ('22.1.C', 22, 1, 'C', 'Stabilimenti ed impianti ove si produce acqua ossigenata con concentrazione superiore al 60% di perossido di idrogeno', 'tutti', 5, 0, 'import'),
  ('23.1.C', 23, 1, 'C', 'Stabilimenti ed impianti ove si produce, impiega e/o detiene fosforo e/o sesquisolfuro di fosforo', 'tutti', 5, 0, 'import'),
  ('24.1.C', 24, 1, 'C', 'Stabilimenti ed impianti per la macinazione e la raffinazione dello zolfo; depositi di zolfo con potenzialità superiore a 10.000 kg', 'tutti', 5, 0, 'import'),
  ('25.1.C', 25, 1, 'C', 'Fabbriche di fiammiferi; depositi di fiammiferi con quantitativi in massa superiori a 500 kg', 'tutti', 5, 0, 'import'),
  ('26.1.C', 26, 1, 'C', 'Stabilimenti ed impianti ove si produce, impiega o detiene magnesio, elektron e altre leghe ad alto tenore di magnesio', 'tutti', 5, 0, 'import'),
  ('27.1.B', 27, 1, 'B', 'Mulini per cereali ed altre macinazioni con potenzialità giornaliera superiore a 20.000 kg; depositi di cereali e di altre macinazioni con quantitativi in massa superiori a 50.000 kg', 'Depositi di cereali e di altre macinazioni fino a 100.000 kg', 5, 0, 'import'),
  ('27.2.C', 27, 2, 'C', 'Mulini per cereali ed altre macinazioni con potenzialità giornaliera superiore a 20.000 kg; depositi di cereali e di altre macinazioni con quantitativi in massa superiori a 50.000 kg', 'Mulini per cereali ed altre macinazioni', 5, 0, 'import'),
  ('27.3.C', 27, 3, 'C', 'Mulini per cereali ed altre macinazioni con potenzialità giornaliera superiore a 20.000 kg; depositi di cereali e di altre macinazioni con quantitativi in massa superiori a 50.000 kg', 'depositi oltre 100.000 kg', 5, 0, 'import'),
  ('28.1.C', 28, 1, 'C', 'Impianti per l''essiccazione di cereali e di vegetali in genere con depositi di prodotto essiccato con quantitativi in massa superiori a 50.000 kg', 'tutti', 5, 0, 'import'),
  ('29.1.C', 29, 1, 'C', 'Stabilimenti ove si producono surrogati del caffè', 'tutti', 5, 0, 'import'),
  ('30.1.C', 30, 1, 'C', 'Zuccherifici e raffinerie dello zucchero', 'tutti', 5, 0, 'import'),
  ('31.1.C', 31, 1, 'C', 'Pastifici e/o riserie con produzione giornaliera superiore a 50.000 kg', 'tutti', 5, 0, 'import'),
  ('32.1.C', 32, 1, 'C', 'Stabilimenti ed impianti ove si lavora e/o detiene foglia di tabacco con processi di essiccazione con oltre 100 addetti o con quantitativi globali in ciclo e/o in deposito superiori a 50.000 kg', 'tutti', 5, 0, 'import'),
  ('33.1.C', 33, 1, 'C', 'Stabilimenti ed impianti per la produzione della carta e dei cartoni e di allestimento di prodotti cartotecnici in genere con oltre 25 addetti o con materiale in lavorazione e/o in deposito superiore a 50.000 kg', 'tutti', 5, 0, 'import'),
  ('34.1.B', 34, 1, 'B', 'Depositi di carta, cartoni e prodotti cartotecnici, archivi di materiale cartaceo, biblioteche, depositi per la cernita della carta usata, di stracci di cascami e di fibre tessili per l''industria della carta, con quantitativi in massa superiori a 5.000 kg.', 'fino a 50.000 kg', 5, 1, 'import'),
  ('34.2.C', 34, 2, 'C', 'Depositi di carta, cartoni e prodotti cartotecnici, archivi di materiale cartaceo, biblioteche, depositi per la cernita della carta usata, di stracci di cascami e di fibre tessili per l''industria della carta, con quantitativi in massa superiori a 5.000 kg.', 'oltre 50.000 kg', 5, 1, 'import'),
  ('35.1.B', 35, 1, 'B', 'Stabilimenti, impianti, depositi ove si producono, impiegano e/o detengono carte fotografiche, calcografiche, eliografiche e cianografiche, pellicole cinemato-grafiche, radiografiche e fotografiche con materiale in lavorazione e/o in deposito superiore a 5.000 kg', 'depositi fino a 20.000 kg', 5, 0, 'import'),
  ('35.2.C', 35, 2, 'C', 'Stabilimenti, impianti, depositi ove si producono, impiegano e/o detengono carte fotografiche, calcografiche, eliografiche e cianografiche, pellicole cinemato-grafiche, radiografiche e fotografiche con materiale in lavorazione e/o in deposito superiore a 5.000 kg', 'tutti', 5, 0, 'import'),
  ('36.1.B', 36, 1, 'B', 'Depositi di legnami da costruzione e da lavorazione, di legna da ardere, di paglia, di fieno, di canne, di fascine, di carbone vegetale e minerale, di carbonella, di sughero e di altri prodotti affini con quantitativi in massa superiori a 50.000 kg con esclusione dei depositi all''aperto con distanze di sicurezza esterne superiori a 100 m', 'fino a 500.000 kg', 5, 0, 'import'),
  ('36.2.C', 36, 2, 'C', 'Depositi di legnami da costruzione e da lavorazione, di legna da ardere, di paglia, di fieno, di canne, di fascine, di carbone vegetale e minerale, di carbonella, di sughero e di altri prodotti affini con quantitativi in massa superiori a 50.000 kg con esclusione dei depositi all''aperto con distanze di sicurezza esterne superiori a 100 m', 'oltre 500.000 kg', 5, 0, 'import'),
  ('37.1.B', 37, 1, 'B', 'Stabilimenti e laboratori per la lavorazione del legno con materiale in lavorazione e/o in deposito superiore a 5.000 kg', 'fino a 50.000 kg', 5, 0, 'import'),
  ('37.2.C', 37, 2, 'C', 'Stabilimenti e laboratori per la lavorazione del legno con materiale in lavorazione e/o in deposito superiore a 5.000 kg', 'oltre 50.000 kg', 5, 0, 'import'),
  ('38.1.B', 38, 1, 'B', 'Stabilimenti ed impianti ove si producono, lavorano e/o detengono fibre tessili e tessuti naturali e artificiali, tele cerate, linoleum e altri prodotti affini, con quantitativi in massa superiori a 5.000 kg', 'fino a 10.000 kg', 5, 0, 'import'),
  ('38.2.C', 38, 2, 'C', 'Stabilimenti ed impianti ove si producono, lavorano e/o detengono fibre tessili e tessuti naturali e artificiali, tele cerate, linoleum e altri prodotti affini, con quantitativi in massa superiori a 5.000 kg', 'oltre 10.000 kg', 5, 0, 'import'),
  ('39.1.C', 39, 1, 'C', 'Stabilimenti per la produzione di arredi, di abbigliamento, della lavorazione della pelle e calzaturifici, con oltre 25 addetti.', 'tutti', 5, 0, 'import'),
  ('40.1.C', 40, 1, 'C', 'Stabilimenti ed impianti per la preparazione del crine vegetale, della trebbia e simili, lavorazione della paglia, dello sparto e simili, lavorazione del sughero, con quantitativi in massa in lavorazione o in deposito superiori a 5.000 kg', 'tutti', 5, 0, 'import'),
  ('41.1.A', 41, 1, 'A', 'Teatri e studi per le riprese cinemato-grafiche e televisive', 'fino a 25 persone presenti', 5, 0, 'import'),
  ('41.2.B', 41, 2, 'B', 'Teatri e studi per le riprese cinemato-grafiche e televisive', 'oltre 25 e fino a 100 persone presenti', 5, 0, 'import'),
  ('41.3.C', 41, 3, 'C', 'Teatri e studi per le riprese cinemato-grafiche e televisive', 'oltre 100 persone presenti', 5, 0, 'import'),
  ('42.1.B', 42, 1, 'B', 'Laboratori per la realizzazione di attrezzerie e scenografie, compresi i relativi depositi, di superficie complessiva superiore a 200 m2', 'fino a 2.000 m2', 5, 0, 'import'),
  ('42.2.C', 42, 2, 'C', 'Laboratori per la realizzazione di attrezzerie e scenografie, compresi i relativi depositi, di superficie complessiva superiore a 200 m2', 'oltre 2.000 m2', 5, 0, 'import'),
  ('43.1.B', 43, 1, 'B', 'Stabilimenti ed impianti per la produzione, lavorazione e rigenerazione della gomma e/o laboratori di vulcanizzazione di oggetti di gomma, con quantitativi in massa superiori a 5.000 kg; depositi di prodotti della gomma, pneumatici e simili, con quantitativi in massa superiori a 10.000 kg', 'depositi fino a 50.000 kg', 5, 0, 'import'),
  ('43.2.C', 43, 2, 'C', 'Stabilimenti ed impianti per la produzione, lavorazione e rigenerazione della gomma e/o laboratori di vulcanizzazione di oggetti di gomma, con quantitativi in massa superiori a 5.000 kg; depositi di prodotti della gomma, pneumatici e simili, con quantitativi in massa superiori a 10.000 kg', 'Stabilimenti ed impianti per la produzione, lavorazione e rigenerazione e/o laboratori', 5, 0, 'import'),
  ('43.3.C', 43, 3, 'C', 'Stabilimenti ed impianti per la produzione, lavorazione e rigenerazione della gomma e/o laboratori di vulcanizzazione di oggetti di gomma, con quantitativi in massa superiori a 5.000 kg; depositi di prodotti della gomma, pneumatici e simili, con quantitativi in massa superiori a 10.000 kg', 'depositi oltre 50.000 kg', 5, 0, 'import'),
  ('44.1.B', 44, 1, 'B', 'Stabilimenti, impianti, depositi ove si producono, lavorano e/o detengono materie plastiche, con quantitativi in massa superiori a 5.000 kg', 'depositi fino a 50.000 kg', 5, 0, 'import'),
  ('44.2.C', 44, 2, 'C', 'Stabilimenti, impianti, depositi ove si producono, lavorano e/o detengono materie plastiche, con quantitativi in massa superiori a 5.000 kg', 'Stabilimenti ed impianti', 5, 0, 'import'),
  ('44.3.C', 44, 3, 'C', 'Stabilimenti, impianti, depositi ove si producono, lavorano e/o detengono materie plastiche, con quantitativi in massa superiori a 5.000 kg', 'depositi oltre 50.000 kg', 5, 0, 'import'),
  ('45.1.B', 45, 1, 'B', 'Stabilimenti ed impianti ove si producono e lavorano resine sintetiche e naturali, fitofarmaci, coloranti organici e intermedi e prodotti farmaceutici con l''impiego di solventi ed altri prodotti infiammabili', 'fino a 25 addetti', 5, 0, 'import'),
  ('45.2.C', 45, 2, 'C', 'Stabilimenti ed impianti ove si producono e lavorano resine sintetiche e naturali, fitofarmaci, coloranti organici e intermedi e prodotti farmaceutici con l''impiego di solventi ed altri prodotti infiammabili', 'oltre 25 addetti', 5, 0, 'import'),
  ('46.1.B', 46, 1, 'B', 'Depositi di fitofarmaci e/o di concimi chimici a base di nitrati e/o fosfati con quantitativi in massa superiori a 50.000 kg', 'fino a 100.000 kg', 5, 0, 'import'),
  ('46.2.C', 46, 2, 'C', 'Depositi di fitofarmaci e/o di concimi chimici a base di nitrati e/o fosfati con quantitativi in massa superiori a 50.000 kg', 'oltre 100.000 kg', 5, 0, 'import'),
  ('47.1.B', 47, 1, 'B', 'Stabilimenti ed impianti per la fabbricazione di cavi e conduttori elettrici isolati, con quantitativi in massa in lavorazione e/o in deposito superiori a 10.000 kg; depositi e/o rivendite di cavi elettrici isolati con quantitativi in massa superiori a 10.000 kg.', 'fino a 100.000 kg', 5, 0, 'import'),
  ('47.2.C', 47, 2, 'C', 'Stabilimenti ed impianti per la fabbricazione di cavi e conduttori elettrici isolati, con quantitativi in massa in lavorazione e/o in deposito superiori a 10.000 kg; depositi e/o rivendite di cavi elettrici isolati con quantitativi in massa superiori a 10.000 kg.', 'oltre 100.000 kg', 5, 0, 'import'),
  ('48.1.B', 48, 1, 'B', 'Centrali termoelet-triche, macchine elettriche fisse con presenza di liquidi isolanti combustibili in quantitativi superiori a 1 m3', 'Macchine elettriche', 5, 0, 'import'),
  ('48.2.C', 48, 2, 'C', 'Centrali termoelet-triche, macchine elettriche fisse con presenza di liquidi isolanti combustibili in quantitativi superiori a 1 m3', 'Centrali termoelettriche.', 5, 0, 'import'),
  ('49.1.A', 49, 1, 'A', 'Gruppi per la produzione di energia elettrica sussidiaria con motori endotermici ed impianti di cogenerazione di potenza complessiva superiore a 25 kW.', 'fino a 350 kW', 5, 1, 'import'),
  ('49.2.B', 49, 2, 'B', 'Gruppi per la produzione di energia elettrica sussidiaria con motori endotermici ed impianti di cogenerazione di potenza complessiva superiore a 25 kW.', 'oltre 350 kW e fino a 700 kW', 5, 1, 'import'),
  ('49.3.C', 49, 3, 'C', 'Gruppi per la produzione di energia elettrica sussidiaria con motori endotermici ed impianti di cogenerazione di potenza complessiva superiore a 25 kW.', 'oltre 700 kW', 5, 1, 'import'),
  ('50.1.B', 50, 1, 'B', 'Stabilimenti ed impianti ove si producono lampade elettriche e simili, pile ed accumulatori elettrici e simili, con oltre 5 addetti', 'fino a 25 addetti', 5, 0, 'import'),
  ('50.2.C', 50, 2, 'C', 'Stabilimenti ed impianti ove si producono lampade elettriche e simili, pile ed accumulatori elettrici e simili, con oltre 5 addetti', 'oltre 25 addetti', 5, 0, 'import'),
  ('51.1.B', 51, 1, 'B', 'Stabilimenti siderurgici e per la produzione di altri metalli con oltre 5 addetti; attività comportanti lavorazioni a caldo di metalli, con oltre 5 addetti, ad esclusione dei laboratori artigiani di oreficeria ed argenteria fino a 25 addetti.', 'fino a 25 addetti. Laboratori artigiani di oreficeria ed argenteria fino a 50 addetti', 5, 0, 'import'),
  ('51.2.B', 51, 2, 'B', 'Stabilimenti siderurgici e per la produzione di altri metalli con oltre 5 addetti; attività comportanti lavorazioni a caldo di metalli, con oltre 5 addetti, ad esclusione dei laboratori artigiani di oreficeria ed argenteria fino a 25 addetti.', 'fino a 25 addetti. Laboratori artigiani di oreficeria ed argenteria fino a 50 addetti', 5, 0, 'import'),
  ('51.3.C', 51, 3, 'C', 'Stabilimenti siderurgici e per la produzione di altri metalli con oltre 5 addetti; attività comportanti lavorazioni a caldo di metalli, con oltre 5 addetti, ad esclusione dei laboratori artigiani di oreficeria ed argenteria fino a 25 addetti.', 'oltre 25 addetti. Laboratori artigiani di oreficeria ed argenteria oltre 50 addetti', 5, 0, 'import'),
  ('51.4.C', 51, 4, 'C', 'Stabilimenti siderurgici e per la produzione di altri metalli con oltre 5 addetti; attività comportanti lavorazioni a caldo di metalli, con oltre 5 addetti, ad esclusione dei laboratori artigiani di oreficeria ed argenteria fino a 25 addetti.', 'oltre 25 addetti. Laboratori artigiani di oreficeria ed argenteria oltre 50 addetti', 5, 0, 'import'),
  ('52.1.B', 52, 1, 'B', 'Stabilimenti, con oltre 5 addetti, per la costruzione di aeromobili, veicoli a motore, materiale rotabile ferroviario e tramviario, carrozzerie e rimorchi per autoveicoli; cantieri navali con oltre 5 addetti', 'fino a 25 addetti', 5, 0, 'import'),
  ('52.2.C', 52, 2, 'C', 'Stabilimenti, con oltre 5 addetti, per la costruzione di aeromobili, veicoli a motore, materiale rotabile ferroviario e tramviario, carrozzerie e rimorchi per autoveicoli; cantieri navali con oltre 5 addetti', 'oltre 25 addetti', 5, 0, 'import'),
  ('53.1.B', 53, 1, 'B', 'Officine per la riparazione di: -veicoli a motore, rimorchi per autoveicoli e carrozzerie, di superficie coperta superiore a 300 m2; -materiale rotabile ferroviario, tramviario e di aeromobili, di superficie coperta superiore a 1.000 m2;', 'a) officine per veicoli a motore, rimorchi per autoveicoli e carrozzerie, di superficie fino a 1.000 m2 b) officine per materiale rotabile ferroviario, tramviario e di aeromobili, di superficie fino a 2.000 m2', 5, 0, 'import'),
  ('53.2.B', 53, 2, 'B', 'Officine per la riparazione di: -veicoli a motore, rimorchi per autoveicoli e carrozzerie, di superficie coperta superiore a 300 m2; -materiale rotabile ferroviario, tramviario e di aeromobili, di superficie coperta superiore a 1.000 m2;', 'a) officine per veicoli a motore, rimorchi per autoveicoli e carrozzerie, di superficie fino a 1.000 m2 b) officine per materiale rotabile ferroviario, tramviario e di aeromobili, di superficie fino a 2.000 m2', 5, 0, 'import'),
  ('53.3.C', 53, 3, 'C', 'Officine per la riparazione di: -veicoli a motore, rimorchi per autoveicoli e carrozzerie, di superficie coperta superiore a 300 m2; -materiale rotabile ferroviario, tramviario e di aeromobili, di superficie coperta superiore a 1.000 m2;', 'a) officine per veicoli a motore, rimorchi per autoveicoli e carrozzerie, di superficie superiore a 1.000 m2 b) officine per materiale rotabile ferroviario, tramviario e di aeromobili, di superficie superiore a 2.000 m2', 5, 0, 'import'),
  ('53.4.C', 53, 4, 'C', 'Officine per la riparazione di: -veicoli a motore, rimorchi per autoveicoli e carrozzerie, di superficie coperta superiore a 300 m2; -materiale rotabile ferroviario, tramviario e di aeromobili, di superficie coperta superiore a 1.000 m2;', 'a) officine per veicoli a motore, rimorchi per autoveicoli e carrozzerie, di superficie superiore a 1.000 m2 b) officine per materiale rotabile ferroviario, tramviario e di aeromobili, di superficie superiore a 2.000 m2', 5, 0, 'import'),
  ('54.1.B', 54, 1, 'B', 'Officine meccaniche per lavorazioni a freddo con oltre 25 addetti.', 'fino a 50 addetti', 5, 0, 'import'),
  ('54.2.C', 54, 2, 'C', 'Officine meccaniche per lavorazioni a freddo con oltre 25 addetti.', 'oltre 50 addetti', 5, 0, 'import'),
  ('55.1.B', 55, 1, 'B', 'Attività di demolizioni di veicoli e simili con relativi depositi, di superficie superiore a 3.000 m2', 'fino a 5.000 m2', 5, 0, 'import'),
  ('55.2.C', 55, 2, 'C', 'Attività di demolizioni di veicoli e simili con relativi depositi, di superficie superiore a 3.000 m2', 'oltre 5.000 m2', 5, 0, 'import'),
  ('56.1.B', 56, 1, 'B', 'Stabilimenti ed impianti ove si producono laterizi, maioliche, porcellane e simili con oltre 25 addetti', 'fino a 50 addetti', 5, 0, 'import'),
  ('56.2.C', 56, 2, 'C', 'Stabilimenti ed impianti ove si producono laterizi, maioliche, porcellane e simili con oltre 25 addetti', 'oltre 50 addetti', 5, 0, 'import'),
  ('57.1.C', 57, 1, 'C', 'Cementifici con oltre 25 addetti', 'tutti', 5, 0, 'import'),
  ('57.2.C', 57, 2, 'C', 'Cementifici con oltre 25 addetti', 'tutti', 5, 0, 'import'),
  ('58.1.B', 58, 1, 'B', 'Pratiche di cui al decreto legislativo 17 marzo 1995, n. 230 e s.m.i. soggette a provvedimenti autorizzativi (art. 27 del decreto legislativo 17 marzo 1995, n. 230 ed art. 13 legge 31 dicembre 1962, n. 1860).', 'Assoggettate a nulla osta di categoria B di cui all''art. 29 del d.lgs. 230/95 s.m.i', 5, 0, 'import'),
  ('58.2.C', 58, 2, 'C', 'Pratiche di cui al decreto legislativo 17 marzo 1995, n. 230 e s.m.i. soggette a provvedimenti autorizzativi (art. 27 del decreto legislativo 17 marzo 1995, n. 230 ed art. 13 legge 31 dicembre 1962, n. 1860).', 'Assoggettate a nulla osta di categoria A di cui all''art. 28 del d.lgs. 230/95 s.m.i e art. 13 della legge n. 1860/62', 5, 0, 'import'),
  ('59.1.C', 59, 1, 'C', 'Autorimesse adibite al ricovero di mezzi utilizzati per il trasporto di materie fissili speciali e di materie radioattive (art. 5 della legge 31 dicembre 1962, n. 1860, sostituito dall''art. 2 del decreto del Presidente della Repubblica 30 dicembre 1965, n. 1704; art. 21 del decreto legislativo 17 marzo 1995, n. 230)', 'tutti', 5, 0, 'import'),
  ('60.1.C', 60, 1, 'C', 'Impianti di deposito delle materie nucleari ed attività assoggettate agli articoli 33 e 52 del decreto legislativo 17 marzo 1995, n. 230 e s.m.i, con esclusione dei depositi in corso di spedizione.', 'tutti', 5, 0, 'import'),
  ('61.1.C', 61, 1, 'C', 'Impianti nei quali siano detenuti combustibili nucleari o prodotti o residui radioattivi [art. 1, lettera b) della legge 31 dicembre 1962, n. 1860]', 'tutti', 5, 0, 'import'),
  ('62.1.C', 62, 1, 'C', 'Impianti relativi all''impiego pacifico dell''energia nucleare ed attività che comportano pericoli di radiazioni ionizzanti derivanti dal predetto impiego: -impianti nucleari; -reattori nucleari, eccettuati quelli che facciano parte di un mezzo di trasporto; -impianti per la preparazione o fabbricazione delle materie nucleari; -impianti per la separazione degli isotopi; -impianti per il trattamento dei combustibili nucleari irradianti; -attività di cui agli articoli 36 e 51 del decreto legislativo 17 marzo 1995, n. 230 e s.m.i.', 'tutti', 5, 0, 'import'),
  ('63.1.B', 63, 1, 'B', 'Stabilimenti per la produzione, depositi di sapone, di candele e di altri oggetti di cera e di paraffina, di acidi grassi, di glicerina grezza quando non sia prodotta per idrolisi, di glicerina raffinata e distillata ed altri prodotti affini, con oltre 500 kg di prodotto in lavorazione e/o deposito.', 'fino a 5.000 kg', 5, 0, 'import'),
  ('63.2.C', 63, 2, 'C', 'Stabilimenti per la produzione, depositi di sapone, di candele e di altri oggetti di cera e di paraffina, di acidi grassi, di glicerina grezza quando non sia prodotta per idrolisi, di glicerina raffinata e distillata ed altri prodotti affini, con oltre 500 kg di prodotto in lavorazione e/o deposito.', 'oltre 5.000 kg', 5, 0, 'import'),
  ('64.1.B', 64, 1, 'B', 'Centri informatici di elaborazione e/o archiviazione dati con oltre 25 addetti', 'fino a 50 addetti', 10, 0, 'import'),
  ('64.2.C', 64, 2, 'C', 'Centri informatici di elaborazione e/o archiviazione dati con oltre 25 addetti', 'oltre 50 addetti', 10, 0, 'import'),
  ('65.1.B', 65, 1, 'B', 'Locali di spettacolo e di trattenimento in genere, impianti e centri sportivi, palestre, sia a carattere pubblico che privato, con capienza superiore a 100 persone, ovvero di superficie lorda in pianta al chiuso superiore a 200 m2 . Sono escluse le manifestazioni temporanee, di qualsiasi genere, che si effettuano in locali o luoghi aperti al pubblico.', 'fino a 200 persone', 5, 0, 'import'),
  ('65.2.C', 65, 2, 'C', 'Locali di spettacolo e di trattenimento in genere, impianti e centri sportivi, palestre, sia a carattere pubblico che privato, con capienza superiore a 100 persone, ovvero di superficie lorda in pianta al chiuso superiore a 200 m2 . Sono escluse le manifestazioni temporanee, di qualsiasi genere, che si effettuano in locali o luoghi aperti al pubblico.', 'oltre 200 persone', 5, 0, 'import'),
  ('66.1.A', 66, 1, 'A', 'Alberghi, pensioni, motel, villaggi albergo, residenze turistico -alberghiere, studentati, villaggi turistici, alloggi agrituristici, ostelli per la gioventù, rifugi alpini, bed & breakfast, dormitori, case per ferie, con oltre 25 posti-letto; Strutture turistico-ricettive nell''aria aperta (campeggi, villaggi-turistici, ecc.) con capacità ricettiva superiore a 400 persone.', 'fino a 50 posti letto', 5, 0, 'import'),
  ('66.2.B', 66, 2, 'B', 'Alberghi, pensioni, motel, villaggi albergo, residenze turistico -alberghiere, studentati, villaggi turistici, alloggi agrituristici, ostelli per la gioventù, rifugi alpini, bed & breakfast, dormitori, case per ferie, con oltre 25 posti-letto; Strutture turistico-ricettive nell''aria aperta (campeggi, villaggi-turistici, ecc.) con capacità ricettiva superiore a 400 persone.', 'oltre 50 posti letto fino a 100 posti letto', 5, 0, 'import'),
  ('66.3.B', 66, 3, 'B', 'Alberghi, pensioni, motel, villaggi albergo, residenze turistico -alberghiere, studentati, villaggi turistici, alloggi agrituristici, ostelli per la gioventù, rifugi alpini, bed & breakfast, dormitori, case per ferie, con oltre 25 posti-letto; Strutture turistico-ricettive nell''aria aperta (campeggi, villaggi-turistici, ecc.) con capacità ricettiva superiore a 400 persone.', 'Strutture turistico-ricettive nell''aria aperta (campeggi, villaggi-turistici, ecc.)', 5, 0, 'import'),
  ('66.4.C', 66, 4, 'C', 'Alberghi, pensioni, motel, villaggi albergo, residenze turistico -alberghiere, studentati, villaggi turistici, alloggi agrituristici, ostelli per la gioventù, rifugi alpini, bed & breakfast, dormitori, case per ferie, con oltre 25 posti-letto; Strutture turistico-ricettive nell''aria aperta (campeggi, villaggi-turistici, ecc.) con capacità ricettiva superiore a 400 persone.', 'oltre 100 posti letto', 5, 0, 'import'),
  ('67.1.A', 67, 1, 'A', 'Scuole di ogni ordine, grado e tipo, collegi, accademie con oltre 100 persone presenti; Asili nido con oltre 30 persone presenti.', 'fino a 150 persone', 5, 0, 'import'),
  ('67.2.B', 67, 2, 'B', 'Scuole di ogni ordine, grado e tipo, collegi, accademie con oltre 100 persone presenti; Asili nido con oltre 30 persone presenti.', 'oltre 150 e fino a 300 persone', 5, 0, 'import'),
  ('67.3.B', 67, 3, 'B', 'Scuole di ogni ordine, grado e tipo, collegi, accademie con oltre 100 persone presenti; Asili nido con oltre 30 persone presenti.', 'asili nido', 5, 0, 'import'),
  ('67.4.C', 67, 4, 'C', 'Scuole di ogni ordine, grado e tipo, collegi, accademie con oltre 100 persone presenti; Asili nido con oltre 30 persone presenti.', 'oltre 300 persone', 5, 0, 'import'),
  ('68.1.A', 68, 1, 'A', 'Strutture sanitarie che erogano prestazioni in regime di ricovero ospedaliero e/o residenziale a ciclo continuativo e/o diurno, case di riposo per anziani con oltre 25 posti letto; Strutture sanitarie che erogano prestazioni di assistenza specialistica in regime ambulatoriale, ivi comprese quelle riabilitative, di diagnostica strumentale e di laboratorio, di superficie complessiva superiore a 500 m2', 'fino a 50 posti letto', 5, 1, 'import'),
  ('68.2.A', 68, 2, 'A', 'Strutture sanitarie che erogano prestazioni in regime di ricovero ospedaliero e/o residenziale a ciclo continuativo e/o diurno, case di riposo per anziani con oltre 25 posti letto; Strutture sanitarie che erogano prestazioni di assistenza specialistica in regime ambulatoriale, ivi comprese quelle riabilitative, di diagnostica strumentale e di laboratorio, di superficie complessiva superiore a 500 m2', 'Strutture riabilitative, di diagnostica strumentale e di laboratorio fino a 1.000 m2', 5, 1, 'import'),
  ('68.3.B', 68, 3, 'B', 'Strutture sanitarie che erogano prestazioni in regime di ricovero ospedaliero e/o residenziale a ciclo continuativo e/o diurno, case di riposo per anziani con oltre 25 posti letto; Strutture sanitarie che erogano prestazioni di assistenza specialistica in regime ambulatoriale, ivi comprese quelle riabilitative, di diagnostica strumentale e di laboratorio, di superficie complessiva superiore a 500 m2', 'Strutture fino a 100 posti letto', 5, 1, 'import'),
  ('68.4.B', 68, 4, 'B', 'Strutture sanitarie che erogano prestazioni in regime di ricovero ospedaliero e/o residenziale a ciclo continuativo e/o diurno, case di riposo per anziani con oltre 25 posti letto; Strutture sanitarie che erogano prestazioni di assistenza specialistica in regime ambulatoriale, ivi comprese quelle riabilitative, di diagnostica strumentale e di laboratorio, di superficie complessiva superiore a 500 m2', 'Strutture riabilitative, di diagnostica strumentale e di laboratorio oltre 1.000 m2', 5, 1, 'import'),
  ('68.5.C', 68, 5, 'C', 'Strutture sanitarie che erogano prestazioni in regime di ricovero ospedaliero e/o residenziale a ciclo continuativo e/o diurno, case di riposo per anziani con oltre 25 posti letto; Strutture sanitarie che erogano prestazioni di assistenza specialistica in regime ambulatoriale, ivi comprese quelle riabilitative, di diagnostica strumentale e di laboratorio, di superficie complessiva superiore a 500 m2', 'oltre 100 posti letto', 5, 1, 'import'),
  ('69.1.A', 69, 1, 'A', 'Locali adibiti ad esposizione e/o vendita all''ingrosso o al dettaglio, fiere e quartieri fieristici, con superficie lorda superiore a 400 m2 comprensiva dei servizi e depositi. Sono escluse le manifestazioni temporanee, di qualsiasi genere, che si effettuano in locali o luoghi aperti al pubblico.', 'fino a 600 m2', 5, 0, 'import'),
  ('69.2.B', 69, 2, 'B', 'Locali adibiti ad esposizione e/o vendita all''ingrosso o al dettaglio, fiere e quartieri fieristici, con superficie lorda superiore a 400 m2 comprensiva dei servizi e depositi. Sono escluse le manifestazioni temporanee, di qualsiasi genere, che si effettuano in locali o luoghi aperti al pubblico.', 'oltre 600 e fino a 1.500 m2', 5, 0, 'import'),
  ('69.3.C', 69, 3, 'C', 'Locali adibiti ad esposizione e/o vendita all''ingrosso o al dettaglio, fiere e quartieri fieristici, con superficie lorda superiore a 400 m2 comprensiva dei servizi e depositi. Sono escluse le manifestazioni temporanee, di qualsiasi genere, che si effettuano in locali o luoghi aperti al pubblico.', 'oltre 1.500 m2', 5, 0, 'import'),
  ('70.1.B', 70, 1, 'B', 'Locali adibiti a depositi di superficie lorda superiore a 1000 m2 con quantitativi di merci e materiali combustibili superiori complessi-vamente a 5.000 kg', 'fino a 3.000 m2', 5, 0, 'import'),
  ('70.2.C', 70, 2, 'C', 'Locali adibiti a depositi di superficie lorda superiore a 1000 m2 con quantitativi di merci e materiali combustibili superiori complessi-vamente a 5.000 kg', 'oltre 3.000 m2', 5, 0, 'import'),
  ('71.1.A', 71, 1, 'A', 'Aziende ed uffici con oltre 300 persone presenti', 'fino a 500 persone', 10, 1, 'import'),
  ('71.2.B', 71, 2, 'B', 'Aziende ed uffici con oltre 300 persone presenti', 'oltre 500 e fino a 800 persone', 10, 1, 'import'),
  ('71.3.C', 71, 3, 'C', 'Aziende ed uffici con oltre 300 persone presenti', 'oltre 800 persone', 10, 1, 'import'),
  ('72.1.C', 72, 1, 'C', 'Edifici sottoposti a tutela ai sensi del d.lgs. 22 gennaio 2004, n. 42, aperti al pubblico, destinati a contenere biblioteche ed archivi, musei, gallerie, esposizioni e mostre, nonché qualsiasi altra attività contenuta nel presente Allegato.', 'tutti', 10, 1, 'import'),
  ('73.1.B', 73, 1, 'B', 'Edifici e/o complessi edilizi a uso terziario e/o industriale caratterizzati da promiscuità strutturale e/o dei sistemi delle vie di esodo e/o impiantistica con presenza di persone superiore a 300 unità, ovvero di superficie complessiva superiore a 5.000 m2, indipenden-temente dal numero di attività costituenti e dalla relativa diversa titolarità.', 'fino a 500 unità ovvero fino a 6.000 m2', 5, 0, 'import'),
  ('73.2.C', 73, 2, 'C', 'Edifici e/o complessi edilizi a uso terziario e/o industriale caratterizzati da promiscuità strutturale e/o dei sistemi delle vie di esodo e/o impiantistica con presenza di persone superiore a 300 unità, ovvero di superficie complessiva superiore a 5.000 m2, indipenden-temente dal numero di attività costituenti e dalla relativa diversa titolarità.', 'oltre 500 unità ovvero oltre 6.000 m2', 5, 0, 'import'),
  ('74.1.A', 74, 1, 'A', 'Impianti per la produzione di calore alimentati a combustibile solido, liquido o gassoso con potenzialità superiore a 116 kW', 'fino a 350 kW', 5, 1, 'import'),
  ('74.2.B', 74, 2, 'B', 'Impianti per la produzione di calore alimentati a combustibile solido, liquido o gassoso con potenzialità superiore a 116 kW', 'oltre 350 kW e fino a 700 kW', 5, 1, 'import'),
  ('74.3.C', 74, 3, 'C', 'Impianti per la produzione di calore alimentati a combustibile solido, liquido o gassoso con potenzialità superiore a 116 kW', 'oltre 700 kW', 5, 1, 'import'),
  ('75.1.A', 75, 1, 'A', 'Autorimesse pubbliche e private, parcheggi pluriplano e meccanizzati di superficie complessiva coperta superiore a 300 m2; locali adibiti al ricovero di natanti ed aeromobili di superficie superiore a 500 m2; depositi di mezzi rotabili (treni, tram ecc.) di superficie coperta superiore a 1.000 m2.', 'Autorimesse fino a 1.000 m2', 5, 1, 'import'),
  ('75.2.B', 75, 2, 'B', 'Autorimesse pubbliche e private, parcheggi pluriplano e meccanizzati di superficie complessiva coperta superiore a 300 m2; locali adibiti al ricovero di natanti ed aeromobili di superficie superiore a 500 m2; depositi di mezzi rotabili (treni, tram ecc.) di superficie coperta superiore a 1.000 m2.', 'Autorimesse oltre 1.000 m2 e fino a 3.000 m2', 5, 1, 'import'),
  ('75.3.B', 75, 3, 'B', 'Autorimesse pubbliche e private, parcheggi pluriplano e meccanizzati di superficie complessiva coperta superiore a 300 m2; locali adibiti al ricovero di natanti ed aeromobili di superficie superiore a 500 m2; depositi di mezzi rotabili (treni, tram ecc.) di superficie coperta superiore a 1.000 m2.', 'ricovero di natanti ed aeromobili oltre 500 m2 e fino a 1000 m2', 5, 1, 'import'),
  ('75.4.C', 75, 4, 'C', 'Autorimesse pubbliche e private, parcheggi pluriplano e meccanizzati di superficie complessiva coperta superiore a 300 m2; locali adibiti al ricovero di natanti ed aeromobili di superficie superiore a 500 m2; depositi di mezzi rotabili (treni, tram ecc.) di superficie coperta superiore a 1.000 m2.', 'Autorimesse oltre 3000 m2', 5, 1, 'import'),
  ('75.5.C', 75, 5, 'C', 'Autorimesse pubbliche e private, parcheggi pluriplano e meccanizzati di superficie complessiva coperta superiore a 300 m2; locali adibiti al ricovero di natanti ed aeromobili di superficie superiore a 500 m2; depositi di mezzi rotabili (treni, tram ecc.) di superficie coperta superiore a 1.000 m2.', 'ricovero di natanti ed aeromobili di superficie oltre i 1000 m2', 5, 1, 'import'),
  ('75.6.C', 75, 6, 'C', 'Autorimesse pubbliche e private, parcheggi pluriplano e meccanizzati di superficie complessiva coperta superiore a 300 m2; locali adibiti al ricovero di natanti ed aeromobili di superficie superiore a 500 m2; depositi di mezzi rotabili (treni, tram ecc.) di superficie coperta superiore a 1.000 m2.', 'depositi di mezzi rotabili', 5, 1, 'import'),
  ('76.1.B', 76, 1, 'B', 'Tipografie, litografie, stampa in offset ed attività similari con oltre cinque addetti.', 'fino a 50 addetti', 5, 0, 'import'),
  ('76.2.C', 76, 2, 'C', 'Tipografie, litografie, stampa in offset ed attività similari con oltre cinque addetti.', 'oltre 50 addetti', 5, 0, 'import'),
  ('77.1.A', 77, 1, 'A', 'Edifici destinati ad uso civile con altezza antincendio superiore a 24 m', 'fino a 32 m', 10, 0, 'import'),
  ('77.2.B', 77, 2, 'B', 'Edifici destinati ad uso civile con altezza antincendio superiore a 24 m', 'oltre 32 m e fino a 54 m', 10, 0, 'import'),
  ('77.3.C', 77, 3, 'C', 'Edifici destinati ad uso civile con altezza antincendio superiore a 24 m', 'oltre 54 m', 10, 0, 'import'),
  ('78.1.C', 78, 1, 'C', 'Aerostazioni, stazioni ferroviarie, stazioni marittime, con superficie coperta accessibile al pubblico superiore a 5.000 m2; metropolitane in tutto o in parte sotterranee.', 'tutti', 5, 0, 'import'),
  ('79.1.C', 79, 1, 'C', 'Interporti con superficie superiore a 20.000 m2', 'tutti', 5, 0, 'import'),
  ('80.1.A', 80, 1, 'A', 'Gallerie stradali di lunghezza superiore a 500 m e ferroviarie superiori a 2000 m', 'tutte', 5, 0, 'import');

-- 3. attività soggette delle sedi
CREATE TABLE IF NOT EXISTS sedi_attivita_pi (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_id BIGINT UNSIGNED NOT NULL,
  padiglione_id BIGINT UNSIGNED NULL,
  attivita_id BIGINT UNSIGNED NOT NULL,
  numero SMALLINT NULL COMMENT 'Numero dell''attivita (una sola attiva per numero nella sede: regola di AURA)',
  descrizione VARCHAR(255) NULL,
  stato VARCHAR(20) NOT NULL DEFAULT 'attiva' COMMENT 'attiva, in progetto, cessata',
  tipo_permesso VARCHAR(10) NULL COMMENT 'SCIA, DIA, CPI',
  riferimenti VARCHAR(255) NULL,
  data_scia DATE NULL,
  data_rinnovo DATE NULL,
  prossimo_rinnovo DATE NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_sedi_attivita_pi_sede (sede_id, numero),
  KEY ix_sedi_attivita_pi_rinnovo (prossimo_rinnovo),
  CONSTRAINT fk_sedi_attivita_pi_sede FOREIGN KEY (sede_id) REFERENCES sedi (id),
  CONSTRAINT fk_sedi_attivita_pi_padiglione FOREIGN KEY (padiglione_id) REFERENCES padiglioni (id),
  CONSTRAINT fk_sedi_attivita_pi_attivita FOREIGN KEY (attivita_id) REFERENCES pi_attivita (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Attivita soggette di ogni sede. [AURA 0132]';

-- 4. storico delle pratiche
CREATE TABLE IF NOT EXISTS pi_pratiche (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sede_attivita_id BIGINT UNSIGNED NOT NULL,
  tipo VARCHAR(30) NOT NULL COMMENT 'SCIA, DIA, CPI, Rinnovo periodico, Valutazione progetto, Variante, Voltura, Deroga, Cessazione',
  data DATE NOT NULL,
  riferimenti VARCHAR(255) NULL,
  codice_attivita VARCHAR(10) NULL COMMENT 'Sottoclasse alla data della pratica',
  categoria CHAR(1) NULL COMMENT 'Categoria alla data della pratica',
  esito VARCHAR(100) NULL,
  documento VARCHAR(255) NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  KEY ix_pi_pratiche_attivita (sede_attivita_id, data),
  CONSTRAINT fk_pi_pratiche_attivita FOREIGN KEY (sede_attivita_id) REFERENCES sedi_attivita_pi (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Storico delle pratiche di prevenzione incendi. [AURA 0132]';

-- 5. piano di adeguamento del D.M. 19/3/2015
CREATE TABLE IF NOT EXISTS pi_fasi_2015 (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  articolo VARCHAR(20) NOT NULL,
  fase CHAR(1) NOT NULL,
  descrizione TEXT NOT NULL,
  scadenza DATE NULL,
  norma VARCHAR(255) NULL,
  note TEXT NULL,
  uuid CHAR(36) NOT NULL DEFAULT (UUID()),
  valido_dal DATE NOT NULL DEFAULT (CURRENT_DATE),
  valido_al DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga',
  origine VARCHAR(30) NOT NULL DEFAULT 'manuale',
  creato_il DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  creato_da VARCHAR(60) NULL,
  modificato_il DATETIME NULL ON UPDATE CURRENT_TIMESTAMP,
  modificato_da VARCHAR(60) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uq_pi_fasi_2015 (articolo, fase)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Scadenze del piano di adeguamento antincendio DM 19/3/2015. [AURA 0132]';

INSERT IGNORE INTO pi_fasi_2015 (articolo, fase, descrizione, scadenza, norma, origine) VALUES
  ('art. 2 c. 1', 'd', 'Ulteriore fase di adeguamento delle strutture sanitarie esistenti che hanno aderito al piano', '2027-04-24',
   'D.L. 107/2026 conv. L. 152/2026 (prima 24/4/2026)', 'import'),
  ('art. 2 c. 1', 'e', 'Completamento dell''adeguamento (requisiti residui)', '2029-04-24',
   'D.L. 107/2026 conv. L. 152/2026 (prima 24/4/2028)', 'import'),
  ('art. 2 c. 2', 'd', 'Adeguamento per lotti fino almeno al 70% della superficie', '2027-04-24',
   'D.L. 107/2026 conv. L. 152/2026 (prima 24/4/2026)', 'import'),
  ('art. 2 c. 2', 'e', 'Completamento dell''adeguamento (requisiti residui)', '2029-04-24',
   'D.L. 107/2026 conv. L. 152/2026 (prima 24/4/2028)', 'import');

-- note (anche se le tabelle esistevano già)
DROP PROCEDURE IF EXISTS aura_aggiungi_colonna;
DELIMITER $$
CREATE PROCEDURE aura_aggiungi_colonna(IN tabella VARCHAR(64), IN colonna VARCHAR(64), IN definizione VARCHAR(500))
BEGIN
  IF NOT EXISTS (SELECT 1 FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = tabella AND COLUMN_NAME = colonna) THEN
    SET @aura_sql = CONCAT('ALTER TABLE ', tabella, ' ADD COLUMN ', colonna, ' ', definizione);
    PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;
  END IF;
END$$
DELIMITER ;
CALL aura_aggiungi_colonna('pi_attivita', 'note', 'TEXT NULL');
CALL aura_aggiungi_colonna('pi_fasi_2015', 'note', 'TEXT NULL');
DROP PROCEDURE aura_aggiungi_colonna;

-- 6. permessi personali (stessa collazione di users.id, per la chiave esterna)
SET @aura_coll := (SELECT COLLATION_NAME FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'id');
SET @aura_cs := (SELECT CHARACTER_SET_NAME FROM information_schema.COLUMNS
                 WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'users' AND COLUMN_NAME = 'id');
SET @aura_sql := CONCAT(
  'CREATE TABLE IF NOT EXISTS utente_voci (',
  ' user_id VARCHAR(36) CHARACTER SET ', COALESCE(@aura_cs, 'utf8mb4'), ' COLLATE ', COALESCE(@aura_coll, 'utf8mb4_0900_ai_ci'), ' NOT NULL,',
  ' voce VARCHAR(50) NOT NULL,',
  ' permesso VARCHAR(10) NOT NULL DEFAULT ''mostra'',',
  ' PRIMARY KEY (user_id, voce),',
  ' CONSTRAINT fk_utente_voci_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE',
  ') ENGINE=InnoDB COMMENT=''Permessi personali sulle voci del menu (prevalgono sul gruppo). [AURA 0132]''');
PREPARE passo FROM @aura_sql; EXECUTE passo; DEALLOCATE PREPARE passo;

-- Verifica
SELECT 'pi_attivita' AS tabella, COUNT(*) AS righe FROM pi_attivita
UNION ALL SELECT 'pi_fasi_2015', COUNT(*) FROM pi_fasi_2015
UNION ALL SELECT 'colonne nuove di sedi', COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'sedi'
    AND COLUMN_NAME IN ('altezza_ai','quota_min_piani','max_comparto','irai_full','scale_protette','posti_letto','num_pos',
                        'pi_regola_tecnica','pi_piano_2015','pi_fase_2015','pi_cartella')
UNION ALL SELECT 'utente_voci', COUNT(*) FROM utente_voci;
