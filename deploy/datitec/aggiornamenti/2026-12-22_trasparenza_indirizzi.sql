-- AURA – Trasparenza: indirizzi delle pagine dell'AUSL della Romagna per il registro degli obblighi (22/12/2026).
-- Da eseguire dopo la migrazione 0134. Rieseguibile: scrive solo gli indirizzi e i filtri che mancano, non tocca quelli
-- cambiati a mano. Il worker legge le pagine da solo entro pochi minuti dalla riga nuova.
SET NAMES utf8mb4;
-- l'ente con «Romagna» nel nome o, se ce n'è uno solo, quello
SET @ente := COALESCE((SELECT e.id FROM enti e WHERE e.nome LIKE '%Romagna%' ORDER BY e.id LIMIT 1),
                      (SELECT MIN(e.id) FROM enti e HAVING COUNT(*) = 1));
SET @s := 'https://amministrazionetrasparente.auslromagna.it/amministrazione-trasparente/';
SET @a := CONCAT(@s, 'bandi-gara-contratti/obblighi-2024/avvisi-e-procedure/');
SET @p1 := 'https://auslromagna.trasparenza-valutazione-merito.it/web/trasparenza/dettaglio-trasparenza?p_p_id=jcitygovmenutrasversaleleftcolumn_WAR_jcitygovalbiportlet&p_p_lifecycle=0&p_p_state=normal&p_p_mode=view&p_p_col_id=column-2&p_p_col_count=1&_jcitygovmenutrasversaleleftcolumn_WAR_jcitygovalbiportlet_current-page-parent=';
SET @p2 := '&_jcitygovmenutrasversaleleftcolumn_WAR_jcitygovalbiportlet_current-page=';

INSERT INTO tr_obblighi (ente_id, codice, titolo, norma, frequenza, tabella, ordine, url, url_portale, filtro)
SELECT @ente, v.* FROM (
  SELECT 'affidamenti_diretti' AS codice, 'Affidamenti diretti' AS titolo, 'Art. 37 d.lgs. 33/2013; art. 28 d.lgs. 36/2023; delibere ANAC 264 e 601/2023' AS norma, 'tempestivo' AS frequenza, 'affidamenti' AS tabella, 10 AS ordine, CONCAT(@a, 'affidamenti-diretti') AS url, CONCAT(@p1, '29013', @p2, '29016') AS url_portale, NULL AS filtro
  UNION ALL
  SELECT 'procedure_lavori', 'Procedure per lavori', 'Art. 37 d.lgs. 33/2013; art. 28 d.lgs. 36/2023; delibere ANAC 264 e 601/2023', 'tempestivo', 'lavori', 20, CONCAT(@a, 'procedure-lavori'), CONCAT(@p1, '29013', @p2, '29016'), NULL
  UNION ALL
  SELECT 'procedure_servizi_forniture', 'Procedure per forniture e servizi', 'Art. 37 d.lgs. 33/2013; art. 28 d.lgs. 36/2023; delibere ANAC 264 e 601/2023', 'tempestivo', 'servizi_forniture', 30, CONCAT(@a, 'procedure-forniture-servizi'), CONCAT(@p1, '29013', @p2, '29016'), NULL
  UNION ALL
  SELECT 'somma_urgenza', 'Procedure di somma urgenza', 'Art. 140 d.lgs. 36/2023; art. 42 d.lgs. 33/2013', 'tempestivo', 'somma_urgenza', 40, CONCAT(@a, 'procedure-di-somma-urgenza'), CONCAT(@p1, '29013', @p2, '29019'), NULL
  UNION ALL
  SELECT 'programma_lavori', 'Programma triennale dei lavori pubblici ed elenco annuale', 'Art. 38, c. 2, d.lgs. 33/2013; art. 37 d.lgs. 36/2023', 'annuale', NULL, 50, CONCAT(@s, 'bandi-gara-contratti/obblighi-2024/sezione-generale/comunicazione-mancata-redazione-programmazione-triennale'), CONCAT(@p1, '16376', @p2, '16378'), NULL
  UNION ALL
  SELECT 'opere_tempi_costi', 'Tempi, costi e indicatori delle opere pubbliche', 'Art. 38, c. 2, d.lgs. 33/2013', 'tempestivo', NULL, 60, CONCAT(@p1, '16376', @p2, '16379'), NULL, NULL
  UNION ALL
  SELECT 'progetti_cup', 'Elenco annuale dei progetti di investimento pubblico (CUP)', 'Art. 11, c. 2-quater, l. 3/2003', 'annuale', NULL, 70, CONCAT(@p1, '16396', @p2, '24805'), NULL, 'attività tecniche'
  UNION ALL
  SELECT 'patrimonio', 'Patrimonio immobiliare (senza i canoni di locazione)', 'Art. 30 d.lgs. 33/2013', 'trimestrale', NULL, 80, CONCAT(@p1, '16357', @p2, '16358'), NULL, NULL
  UNION ALL
  SELECT 'procedimenti', 'Tipologie di procedimento dell''ufficio tecnico', 'Art. 35 d.lgs. 33/2013', 'tempestivo', NULL, 90, CONCAT(@p1, '16340', @p2, '16342'), NULL, 'attività tecniche'
) v
ON DUPLICATE KEY UPDATE
  controllato_il = IF(tr_obblighi.url IS NULL, NULL, tr_obblighi.controllato_il),
  filtro = IF(tr_obblighi.url IS NULL, COALESCE(tr_obblighi.filtro, VALUES(filtro)), tr_obblighi.filtro),
  url_portale = COALESCE(tr_obblighi.url_portale, VALUES(url_portale)),
  url = COALESCE(tr_obblighi.url, VALUES(url));

SELECT 'obblighi con indirizzo' AS controllo, COUNT(*) AS valore FROM tr_obblighi WHERE ente_id = @ente AND url IS NOT NULL;
