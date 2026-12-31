# Relazioni guidate: DOCFAP, DIP e dossier dell'immobile (31/12/2026)

Tre tipi di relazione per il motore di Atti → Relazioni (contratto in `common/redazione/base.py`). Raccolgono i dati di AURA e le risposte, fanno i conti
in Python e danno le sezioni; il motore scrive i testi, salva la bozza ed esporta. Ogni sezione ha un testo già pronto: il documento si fa anche con il
modello spento. AURA non firma, non approva e non sceglie la soluzione.

| File | Che cosa fa |
|---|---|
| `dati_sede.py` | legge una sede da Patrimonio, Affitti, Prevenzione incendi, Energia, Manutenzione, Contratti e BIM, ogni fonte con il suo permesso |
| `schede_sede.py` | gli stessi dati in frasi, tabelle e fonti |
| `progetto.py`, `progetto.yaml` | soglie di legge, tipi d'intervento, documenti necessari, controlli di qualità |
| `convenienza.py`, `convenienza_excel.py` | confronto economico delle alternative; lo stesso conto in Excel con le formule |
| `docfap.py`, `dip.py` | le domande e le sezioni dei due documenti |
| `immobile.py`, `immobile.yaml`, `immobile_regole.py` | dossier: scopi, capitoli, pesi, documenti e regole sulle incongruenze |

## DOCFAP
Struttura dell'allegato I.7, art. 2: quadro esigenziale; stato di fatto e inquadramento (lettere a, b); opzione zero e alternative (c, d); tempi (e) e costi
(f); analisi economica; matrice e soluzione proposta (g, comma 7). Una tabella finale dice dove si trova ogni contenuto obbligatorio. Tipi d'intervento:
antincendio, impianti, ristrutturazione, sismica, fotovoltaico, cogenerazione, altro. Le alternative (da 1 a 3) le scrive chi compila.

Conti: investimento = lavori + imprevisti + spese tecniche + IVA; flusso annuo = costo attuale − costo nuovo + ricavi − rinnovo; VAN, TIR, tempo di ritorno
non attualizzato, costo del ciclo di vita, costo annuo equivalente, sensitività su tasso, lavori, costi e ricavi. Con il partenariato si confronta il canone
con l'appalto, compresi i rischi che resterebbero all'ente. Il foglio Excel ha le celle gialle da cambiare; una prova confronta Excel e Python.

## DIP
Una sezione per ogni lettera dell'art. 3, comma 1 (dalla a alla v). Il quadro economico è quello vigente in Procedimento, se la relazione è legata a un
contratto; altrimenti si calcola dalle risposte con le voci di `common/contabilita/quadro.py`. AURA propone la procedura dagli importi, dice se il BIM è
dovuto e calcola le date delle fasi.

## Dossier dell'immobile
Lo scopo (vendita, locazione, lavori, ispezione) ordina e pesa i capitoli. Punti critici = gravità × peso del capitolo. Regole: sede senza titolo; titolo e
locazioni o visure che si contraddicono; unità senza visura, soppresse o con visura vecchia; superfici diverse; locazioni scadute, senza scadenza o non
registrate; rinnovi antincendio, APE, autorizzazioni e contratti oltre la data. I nomi delle controparti stanno solo nella tabella delle locazioni e non
passano al modello; codici fiscali e contatti non si leggono. Documento riservato: solo modello interno.

## Norme (controllate il 31/12/2026)
- D.Lgs. 36/2023, allegato I.7, artt. 2, 3, 5, 6 e 22: testo aggiornato al D.Lgs. 209/2024, <https://www.bosettiegatti.eu/info/norme/statali/2023_0036_A.htm>;
  artt. 14, 37, 41, 43, 44, 50, 57, 108, 175: <https://www.bosettiegatti.eu/info/norme/statali/2023_0036.htm>.
- Soglia europea dei lavori 5.404.000 € dal 1/1/2026 (`common/procedimento/regole.py`). BIM sopra 2 milioni di euro dal 1/1/2025, o sopra la soglia europea per i beni
  culturali; manutenzione esclusa. Imprevisti fra il 5 e il 10%.
- CAM edilizia: D.M. 24/11/2025, in vigore dal 2/2/2026, <https://www.lavoripubblici.it/news/cam-edilizia-2025-quando-si-applicano-transitorio-37888>.
- Finanza di progetto: D.L. 220/2026, in vigore dal 1/12/2026, senza prelazione, <https://ance.it/2026/12/dl-infrastrutture-le-novita-in-materia-di-finanza-di-progetto/>.
  Da ricontrollare alla conversione in legge.
- Requisiti minimi di prestazione energetica: D.M. 28/10/2025, dal 3/6/2026, <https://ance.it/2026/03/nuovi-requisiti-minimi-di-prestazione-energetica-degli-edifici-al-via-dal-3-giugno/>.
- Le altre norme tecniche elencate per tipo d'intervento sono una proposta: le conferma il progettista. Non sono state ricontrollate una per una.

## Ipotesi da rivedere con l'ufficio
1. Parametri economici: tasso 4%, 20 anni, spese tecniche 12%, imprevisti 5%, sicurezza 3%, IVA 10% e 22%, rischi trattenuti 10% → `progetto.yaml`, `parametri`.
2. Rinnovo a metà vita: impianti e fotovoltaico 10% all'anno 12, cogenerazione 20% all'anno 8 → `progetto.yaml`, `rinnovo`.
3. Regola di confronto: valore attuale netto per fotovoltaico e cogenerazione, costo del ciclo di vita per gli altri → `progetto.yaml`, `regola`.
4. Mesi delle fasi del DIP → `progetto.yaml`, `tempi`.
5. Obiettivi, requisiti, documenti e autorizzazioni di ogni tipo d'intervento → `progetto.yaml`, `tipi`.
6. Età massima dei dati (visura 180 giorni) e scarti fra superfici (5% e 20%) → `immobile.yaml`, `limiti_eta` e `scarti`.
7. Capitoli, pesi e documenti di ogni scopo → `immobile.yaml`, `scopi`; gravità delle regole → `immobile_regole.py`.
8. Contratti «recenti»: aperti o finiti da non più di 5 anni → `dati_sede.py`, `ANNI_RECENTI`.
9. Testo sull'uso dell'IA, prima della firma → `progetto.py`, `DICHIARAZIONE_IA`.

## Limiti
- Non c'è la simulazione oraria dell'energia (curve di carico, autoconsumo): produzione, risparmi e costi annui si scrivono nelle risposte, con la fonte.
- Prezzi costanti, nessun valore residuo, nessun valore economico per gli effetti sociali e ambientali.
- AURA non ha vincoli urbanistici, paesaggistici e archeologici: si scrivono o restano da verificare. Non calcola il corrispettivo della progettazione (allegato I.13)
  e non scrive il capitolato informativo.
- Le modifiche fatte nel foglio Excel non tornano in AURA. Manca il modello Word dell'ufficio.
- Il programma triennale non è ancora in AURA: l'intervento programmato non si precompila.
