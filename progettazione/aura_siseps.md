# AURA – dati ospedalieri SISEPS (server MCP `mcp-siseps`)

Richiesta dell'utente del 19/12/2026: un server MCP che legga la banca dati SISEPS (Sistema Informativo
Politiche per la Salute e Politiche Sociali, Regione Emilia-Romagna) per posti letto, giornate di degenza
e simili. Decisioni dell'utente dello stesso giorno:

- si comincia da **posti letto** e **giornate di degenza**;
- i dati sono di tutte le AUSL e AOSP: si tengono solo quelli dell'**azienda dell'ente** (AUSL della Romagna);
- **copia periodica**, aggiornata al massimo ogni settimana; i dati sono aggiornati dalla Regione a intervalli
  irregolari, perciò si **controlla ogni notte** se sono variati;
- verificare il livello di dettaglio (presidio, distretto, sede), senza inventare ripartizioni.

## Cosa espone SISEPS (verificato il 19/12/2026)

Le pagine di SISEPS (https://salute.regione.emilia-romagna.it/siseps) rimandano, per la reportistica, a
**ReportER** (https://reporter.regione.emilia-romagna.it/ReportER), un'applicazione Angular pubblica che legge
un servizio JSON senza chiave né login: `https://reporter.regione.emilia-romagna.it/ReportERHomeService/methods`.
Nessun open data equivalente su dati.emilia-romagna.it per questi report; nessun ETag o Last-Modified.

| Report (catalogo ReportER) | Fonte | Righe fino a | Colonne | Anni |
|---|---|---|---|---|
| STATS-13-1-1-1 «Posti Letto per Bilancio Annuale» | Anagrafe strutture | azienda → presidio → **stabilimento** → disciplina → reparto | regime (day hospital, ordinario, day surgery), tipologia | 1999–2026 (al 31/12; anno in corso all'ultimo mese: «30/11/2026») |
| STATS-10-2-1-2 «Giornate» | banca dati SDO | area vasta → azienda → presidio → **stabilimento** → disciplina di dimissione | regime (degenza ordinaria, day hospital = accessi) | 1999–2026 (2026 provvisorio) |
| STATS-10-2-1-1 «Dimessi» | banca dati SDO | come «Giornate» | regime | come sopra |
| VIEW-1002 «Ospedali» (anagrafe) | Anagrafe strutture | stabilimento | indirizzo, telefono, tipo (pubblico/privato), reparti; filtri azienda → distretto → comune | attuale |

Altri report utili per dopo: STATS-13-1-1-2 posti letto mensili, STATS-17-1-1-1 indicatori dei posti letto
medi (presenza media, occupazione, rotazione, turnover per azienda/presidio/disciplina), STATS-10-4-1-1
degenza media e ICP, STATS-35-* posti letto residenziali (per distretto).

**Livello di dettaglio, risposta al dubbio dell'utente.** I report ospedalieri arrivano sotto il presidio fino
allo **stabilimento**, cioè l'ospedale fisico: il «PRESIDIO OSPEDALIERO RICCIONE-CATTOLICA» ha due stabilimenti,
«OSPEDALE RICCIONE» e «OSPEDALE CATTOLICA», con posti letto, giornate e dimessi propri; lo stesso per
Rimini/Santarcangelo/Novafeltria, Forlì/Santa Sofia, Cesena/Bagno di Romagna/Cesenatico. Il **distretto** non è
un livello dei report ospedalieri (è un attributo dello stabilimento, dato dall'anagrafe Ospedali). La **sede**
di AURA non esiste in SISEPS: si arriva alla sede abbinando gli stabilimenti alle sedi (molti-a-molti, a mano,
con proposte di AURA). Quando uno stabilimento corrisponde a più sedi il dato vale per tutte insieme: AURA non lo
ripartisce e lo dice negli avvisi.

Tempi: le richieste sui posti letto rispondono in 1-2 secondi (la tabella regionale presidio → stabilimento →
disciplina è una richiesta sola, circa 300 kB); quelle sulle SDO in **circa 10 secondi** l'una, una per
stabilimento e per misura. Un anno di degenze dell'AUSL della Romagna = circa 60 richieste (10 minuti).
ReportER a volte risponde con una tabella vuota a una richiesta valida (visto sulle SDO): il client riprova due
volte dopo 3 secondi; se resta vuota la fonte va in ERRORE e si tengono i dati di prima.

## Architettura

```
ReportER (Regione) ──► worker (giro notturno, common/siseps/aggiorna.py) ──► tabelle siseps_* (database AURA)
                                                                              │
             Archivi → Server MCP → «Dati ospedalieri SISEPS» (api/src/routers/siseps.py, ui/archivi/siseps.dart)
                                                                              │
             mcp-siseps (common/siseps/strumenti.py, common/mcp_server/asgi.py) ◄─ client MCP (AURA, LibreChat...)
```

- `common/siseps/reporter.py`: client del servizio JSON e lettura delle tabelle (anche gerarchiche, celle come
  «1.012», «.» = nessun valore), anagrafe Ospedali.
- `common/siseps/aggiorna.py`: azienda dell'ente (SISEPS_AZIENDA, impostazione dell'ente o nome dell'ente:
  «Azienda USL della Romagna» → ROMAGNA, codice 080114), controllo leggero, scaricamento e salvataggio.
- `common/siseps/abbinamento.py`: proposte stabilimento → sede (stesso comune, parole del nome, sede
  ospedaliera, stessa via e civico; soglia 0,55, al più 3), mai per i privati né per gli stabilimenti rivisti.
- `common/siseps/strumenti.py`: strumenti MCP; `mcp-siseps/src/servizio.py`: il servizio (uno per ente).
- Migrazioni `0117_siseps.sql` (tabelle) e `0117_siseps.sql` (voce in Archivi → Server MCP).

### Controllo notturno e scaricamento

Il worker (worker/src/siseps.py) dopo SISEPS_ORA (le 2), una volta al giorno per ente (data nel database):

1. per ogni fonte un **controllo leggero**: anni disponibili con la loro etichetta (la data di rilevazione dei
   posti letto cambia ogni mese), `lastUpdateDate` dei metadati, riga dell'azienda nei report per azienda degli
   ultimi due anni; impronta SHA-256;
2. **scaricamento** se l'impronta cambia («variato»), se è il primo, se l'utente ha chiesto «Aggiorna ora»
   («richiesto») o se l'ultimo ha almeno SISEPS_GIORNI giorni («settimanale»). Posti letto: tutti gli anni tenuti
   (SISEPS_ANNI, 5). Degenze: tutti al primo scaricamento e con «Aggiorna ora», altrimenti gli ultimi due anni e
   quelli mancanti (le SDO sono lente). Anagrafe Ospedali: anche quando arrivano stabilimenti nuovi;
3. ogni controllo in `siseps_versioni`; un errore di rete lascia i dati di prima e si riprova la notte dopo;
4. dopo uno scaricamento, proposte di abbinamento per gli stabilimenti nuovi (sedi dalle tabelle ex NocoBase).

### Strumenti MCP

| Strumento | Cosa | Filtri |
|---|---|---|
| `elenca_strutture` | presidi e stabilimenti con comune, distretto, pubblico/privato, sedi abbinate | testo, tipo |
| `posti_letto` | posti letto per regime | anno/anni, presidio, stabilimento, sede, disciplina, distretto, tipo, regime, raggruppa (stabilimento, presidio, disciplina, distretto, sede, azienda, stabilimento_disciplina) |
| `giornate_degenza` | giornate ordinarie, accessi DH, dimessi, degenza media ordinaria | come sopra; regime ordinario/day_hospital |
| `stato_aggiornamento` | fonte, ultimo controllo, ultima variazione, ultimo scaricamento, data pubblicata da ReportER, anni | — |

Ogni risultato ha `avvisi` (dato di più sedi insieme, abbinamento solo per presidio o non confermato, sede non
abbinata, dati provvisori, risultato troncato a 500 righe) e `note` sulla fonte.

## Rete

Il worker deve raggiungere in HTTPS (443) `reporter.regione.emilia-romagna.it` (servizio JSON). Non servono
`salute.regione.emilia-romagna.it` né `regioneer.it` (solo pagine e rimandi). Il servizio `mcp-siseps` non
esce dalla rete interna.

## Aperti

- Posti letto mensili e indicatori dei posti letto medi (occupazione, rotazione) quando serviranno.
- Le aziende ospedaliere (AOSP) non sono nell'anagrafe Ospedali per «azienda di ubicazione»: per loro l'azienda
  si scrive per nome (es. «AOSPU PARMA») e il distretto resta vuoto.
- Il worker con più repliche farebbe il giro in ciascuna: AURA ne usa una.
