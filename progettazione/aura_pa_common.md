# AURA – pa-common e Pseudomania: confronto e raccomandazione

Data: 28/11/2026 (agente "pacchetti esterni"). Repository esaminati in sola lettura:

- `francesco74/pa-common` commit `12fad78` (v0.1.1), AGPL-3.0-or-later + NOTICE (attribuzione all'autore).
- `StatoCritico/pseudomania` commit `d490937` (v0.9.3), AGPL-3.0-or-later; l'estensione deriva da
  Privacy Guardrail (DFKI, Apache-2.0), il modulo `vendor/rizzo_pdf` da Rizzo-PII (MIT).

## Stato in AURA (fork di atti-pa)

**pa-common è già integrato**: atti-pa lo installa da tag fisso
(`pa-common[...] @ https://github.com/francesco74/pa-common/archive/refs/tags/v0.1.1.tar.gz`) in
`common/requirements.txt` (extra `fogli`) e `converter/requirements.txt` (extra `tutto`). Lo usano:
`converter/src/main.py`, `converter/src/consumatore.py`, `converter/src/editabile.py` (conversione in Markdown,
LibreOffice, PDF), `api/src/deps.py`, `api/src/routers/strumenti.py`, `common/scansioni.py` (`pa_common.ingresso`).
Non c'è nulla da "collegare": va solo deciso se restare sull'upstream o fare un fork.

## I due progetti non fanno la stessa cosa

| | pa-common | Pseudomania (server `pseudogate` + estensione) |
|---|---|---|
| Scopo | libreria: documenti → **Markdown** per LLM/RAG, controlli sui file in ingresso | applicazione: **pseudonimizzazione reversibile** dei dati personali prima di claude.ai |
| Forma | pacchetto Python installabile (`pyproject`, extra opzionali), nessuna variabile d'ambiente | server FastAPI + PostgreSQL + OpenBao + estensione Chrome; non è una libreria |
| Python | ≥ 3.11 | 3.12–3.13 |
| Dimensione | ~1.850 righe di codice, ~800 di test | ~5.500 righe server Python + estensione JS |

### Tabella delle funzioni

| Funzione | pa-common | Pseudomania | Migliore per AURA |
|---|---|---|---|
| Tipo reale del file dal contenuto (firma, zip, OLE) | `ingresso.tipo_reale`: PDF, ODT/ODS, DOCX/XLSX, DOC/XLS (OLE), RTF, HTML, PNG/JPG/TIF, testo | `files.detect_kind`: PDF, DOCX, XLSX, TXT/MD/CSV | **pa-common** (più formati, compresi gli ODF usati dalla PA) |
| Buste di firma `.p7m` (anche annidate o base64) | sì (`sbusta_p7m`, `asn1crypto`) | no | **pa-common** |
| Rifiuto dei file con macro (`.docm`, `.xlsm`) | no | sì (`detect_office_kind`) | Pseudomania → candidato a PR su pa-common |
| PDF → Markdown (PyMuPDF4LLM, intestazioni/piè ripetuti tolti) | sì | no (estrae il testo per il rilevamento e redige il PDF) | **pa-common** |
| DOC/DOCX/RTF/HTML → Markdown via LibreOffice, ODT letto dall'XML (tabelle con celle unite) | sì | no | **pa-common** |
| Fogli XLSX/XLS/ODS → Markdown (fogli nascosti saltati) | sì | no | **pa-common** |
| OCR | server: modello multimodale (Gemini, OpenAI/vLLM, Anthropic, Mistral, Ollama) con limite richieste e ritentativi; rilevamento pagine scansionate, `blocca_scansioni` | browser: Tesseract.js (`ita`) + MuPDF.js in WebAssembly, tutto locale | pa-common lato server; Tesseract locale sarebbe utile on-premise senza LLM multimodale (idea per PR) |
| Processo separato con tempo massimo reale | `processo` | no | pa-common |
| Pulizia testo OCR, Markdown → testo | `testo` | no | pa-common |
| Riconoscimento dati personali | no | Rizzo-PII (NER esterno) + `detector-lite.js` (regex/checksum CF, IBAN…) | Pseudomania; in atti-pa c'è già `common/dati_personali.py` (LLM, per gli omissis) |
| Sostituzione **reversibile** in DOCX/XLSX a livello OOXML (formattazione, run spezzati, formule intatte) | no | sì (`files/ooxml.py`, `files/office.py`) | **Pseudomania** (unico) |
| Redazione vera dei PDF, rimozione firme digitali, ripristino | no | sì (`files/pdf.py`, `vendor/rizzo_pdf`) | **Pseudomania** (unico) |
| Dizionario cifrato, custodia Shamir, rotazione chiavi, audit | no | sì | Pseudomania (fuori ambito pa-common) |

### Qualità e test (eseguiti nel container il 28/11/2026)

| | pa-common | Pseudomania server |
|---|---|---|
| Test | `pytest`: **32 passati, 1 saltato** (10 s) | `pytest`: **66 passati, 4 saltati, 4 falliti** |
| Note | CI GitHub, test con server OCR finto, PDF e fogli generati al volo | i 4 falliti dipendono dall'ambiente: PyMuPDF più recente di quello fissato (1.28.2) e modulo `tools/custodi` non sul path; non indicano difetti |
| Stile | italiano, docstring con le scelte motivate, errori tipizzati (`errori.py`) | italiano, contratti in `SPEC.md`/`DECISIONI.md`, molto documentato |
| Manutenzione | autore di atti-pa (stesso ciclo di rilascio, tag) | progetto dell'utente, "prima versione non provata in condizioni reali" |

### Licenze

Entrambi **AGPL-3.0-or-later**: compatibili tra loro e con AURA (atti-pa è AGPL-3.0-or-later). pa-common ha nel
`NOTICE` termini aggiuntivi (art. 7): conservare l'attribuzione e indicare le versioni modificate. Pseudomania porta
con sé codice Apache-2.0 (DFKI) e MIT (Rizzo-PII): va mantenuto `THIRD_PARTY_NOTICES.md`. PyMuPDF è AGPL in tutti e due.

## Raccomandazione

1. **pa-common: usare l'upstream, nessun fork.** È già la dipendenza di atti-pa, fissata per tag, mantenuta dallo
   stesso autore di cui AURA è fork, ed è migliore di Pseudomania in tutte le funzioni in comune (tipo dei file,
   PDF, ODF, OCR server). Un fork aggiungerebbe solo il lavoro di riallineamento. Restare su `v0.1.1` e salire di tag
   quando atti-pa lo fa.
2. **Pull request proposte a pa-common** (da Pseudomania, piccole e nello stile della libreria):
   - rifiuto dei pacchetti OOXML con macro (`vnd.ms-word.document.macroEnabled`, `vnd.ms-excel.sheet.macroEnabled`)
     in `ingresso.verifica`, con un'opzione per ammetterli;
   - eventuale fornitore OCR locale `tesseract` (pytesseract, modello `ita`) per gli enti senza modello multimodale.
   La decisione e l'invio delle PR spettano al coordinatore dopo la scelta dell'utente.
3. **Pseudomania non va dentro pa-common**: ha un altro scopo. Se AURA dovrà pseudonimizzare documenti (es. prima di
   un LLM esterno), conviene estrarre da Pseudomania una piccola libreria `pseudogate-files` (motore OOXML + PDF,
   senza crittografia né server) e usarla come dipendenza fissata, come si fa con pa-common. Non urgente.

## Cosa non è stato fatto

Nessun fork, nessuna PR, nessuna modifica ai repository esterni (lo fa il coordinatore dopo la scelta dell'utente).
