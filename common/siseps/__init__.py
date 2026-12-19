"""SISEPS – dati ospedalieri della Regione Emilia-Romagna in AURA (19/12/2026, progettazione/aura_siseps.md).

Il Sistema Informativo Politiche per la Salute e Politiche Sociali (SISEPS) pubblica la sua reportistica
in **ReportER** (https://reporter.regione.emilia-romagna.it/ReportER), un'applicazione web con un servizio
JSON pubblico, senza chiave (`/ReportERHomeService/methods/...`). AURA ne tiene una copia locale, filtrata
sull'azienda dell'ente (ricavata dal suo nome: «Azienda USL di Parma» = «PARMA»), e la serve con il server MCP
`mcp-siseps`:

- [reporter]: client del servizio JSON di ReportER e lettura delle tabelle (anche gerarchiche);
- [modelli]: tabelle siseps_* (0117_siseps.sql);
- [aggiorna]: controllo notturno delle variazioni e scaricamento (worker/src/siseps.py);
- [abbinamento]: proposta di abbinamento stabilimenti → sedi di AURA;
- [strumenti]: strumenti MCP (elenca_strutture, posti_letto, giornate_degenza, stato_aggiornamento).

Livello di dettaglio (verificato il 19/12/2026): posti letto (Anagrafe strutture, report «Posti Letto per
Bilancio Annuale») e giornate/dimessi (banca dati SDO) escono per azienda → presidio → **stabilimento** →
disciplina, con il regime di ricovero (ordinario, day hospital, day surgery). Lo stabilimento è l'ospedale
fisico: due ospedali di comuni vicini riuniti in un unico presidio sono due stabilimenti distinti. Il distretto non è un
livello dei report ospedalieri: lo dà l'anagrafe «Ospedali» (distretto e comune di ubicazione).
"""
