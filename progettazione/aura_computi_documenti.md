# AURA – Dal computo ai documenti (31/12/2026)

Tre strumenti di Contabilità → Computi e SAL, accanto al titolo «Computi in preparazione» (un menu solo sul telefono)
(`frontend/src/lib/ui/contabilita/documenti_computo.dart`). Permessi: quelli di `contabilita.computi`; si scrive solo sui contratti che
l'utente segue, con la regola di Procedimento (`api/src/computi_documenti.py`).

| Strumento | Logica | API | Tabelle |
|---|---|---|---|
| Computo da PDF | `common/contabilita/computo_pdf.py`, `computo_pdf_pagine.py`, `computo_pdf_lavoro.py` | `computi_pdf.py` | `contab_computi_pdf` (0276) |
| Disciplinare tecnico | `common/contabilita/disciplinare.py`, `disciplinare_word.py` | `computi_disciplinare.py` | `contab_disc_paragrafi`, `contab_disc_versioni`, `contab_disciplinari` (0277) |
| Congruità dell'offerta | `common/contabilita/congruita.py`, `congruita_foglio.py` | `computi_offerta.py` | `contab_offerte` (0277) |

## Computo da PDF

**Principio**: il PDF è una stampa, quindi si legge dalla posizione delle parole e poi si rifanno tutti i conti. Nessun modello di IA. Quello che
non torna si dice con la pagina e i due valori; decide l'utente.

**Lettura** (`computo_pdf_pagine.leggi`)
1. `pypdfium2` dà un riquadro per carattere. I caratteri si uniscono in parole dalla distanza, non dagli spazi: due colonne vicine restano
   separate. Pagine ruotate comprese.
2. Una pagina senza testo ma con un'immagine è una scansione: Tesseract sul server (`ocr.leggi_pagina`), foglio raddrizzato fino a 3 gradi.
3. Le linee orizzontali (disegnate, o trovate nella scansione) dicono dove comincia una riga di una tabella con i bordi.

**Interpretazione** (`computo_pdf.interpreta`)
1. I titoli delle colonne si riconoscono da un vocabolario, anche su due righe («Importi» sopra «unitario» e «totale») e con numero e codice
   nella stessa colonna. Il confine fra due colonne è la striscia che meno parole attraversano fra i due titoli.
2. Una voce si apre con il suo numero o il suo codice e si chiude con «sommano» o con i valori sulla riga. Riporti, intestazioni ripetute,
   piè di pagina e numeri di pagina non fanno parte delle voci. Con i bordi, i testi andati a capo in una casella tornano insieme.
3. Le righe senza numeri fra una voce e l'altra sono categorie; «(Cat 1)», «(SpCat 1)», «(SbCat 1)» danno i livelli.
4. «A dedurre» senza segno meno è una detrazione solo se così la somma torna con quella stampata, e viene detto.
5. Il riepilogo finale non si legge.

**Verifica** (`computo_pdf.verifica`), rifatta a ogni salvataggio: prodotto di ogni riga di misura, somma, importo (÷ 100 con unità «%»), riporti
di pagina, totali parziali, totale; virgola spostata di 10, 100, 1000; stesso codice con prezzo o unità diversi; numerazione che salta; valori che
mancano; unità insolite; numeri letti con poca certezza (sotto 60%). Una differenza di un'unità sull'ultimo decimale è «arrotondamento», non un
errore. La voce segnata «Ho controllato» resta segnalata ma non è più fra le dubbie.

**Conferma**: computo in preparazione o file XPWE. Se il totale non coincide, non c'è, o restano voci dubbie, serve `accetta`; lo scarto va nelle
note del computo e nell'audit. Nel computo in preparazione una voce si lega al prezzario solo se codice, prezzo e unità coincidono: se il
prezzo è un altro resta quello del PDF, con il codice seguito da «(PDF)» e il segno «da verificare», così il totale non cambia.

**Dove si legge**: fino a 40 pagine con testo subito, nell'API; altrimenti nel worker (coda «archivi», messaggio `computo_pdf_id`; se si
perde lo riprende la manutenzione; un lavoro fermo da 30 minuti riparte). Limiti: 500 pagine, 80 scansioni, 2.000 voci.

**Limiti noti**: servono i titoli delle colonne; in una tabella senza bordi con i numeri a metà altezza l'inizio della descrizione può finire nella
categoria (segnalato); le quantità con più di due decimali si arrotondano a due nel computo in preparazione (detto nella nota); i livelli
delle categorie diventano un solo testo.

**Prove**: `common/tests/computi_pdf_prova.py` crea PDF con cinque impaginazioni (due stampate da LibreOffice) e le loro scansioni.

## Disciplinare tecnico

**Archivio dei testi** (dell'ente, non del contratto): titolo, testo, norme citate, e a che cosa si applica: codici o inizi di codice, capitoli,
parole. Il testo si scrive con pochi segni (`**grassetto**`, `*corsivo*`, «- », «1. », «### »). Ogni salvataggio è una versione.

**Approvazione**: un testo nasce in bozza, da qualunque parte venga (scritto, Word, modello, esempio). Lo approva una persona, e restano nome e
data. Nel documento entra la **versione approvata**: chi cambia un testo approvato ne crea una versione in bozza e i documenti continuano a
usare quella prima. Cambiare solo codici, capitoli, parole o ordine non tocca l'approvazione. Dalle macro non si approva.

**Montaggio** (`disciplinare.abbina`): per ogni articolo del computo un testo si applica per codice («Y01» vale per «Y01.002» e non per «Y010»),
poi per capitolo (nome uguale a uno dei livelli), poi per parole (tutte quelle di una riga, ridotte alla radice). I paragrafi stanno sotto il
capitolo del primo articolo trovato. Le voci senza testo sono elencate. L'utente ordina, aggiunge, toglie; ciò che toglie non torna con «Cerca altri
testi». Lo stato (approvato, voci coperte, norme) si ricalcola a ogni apertura.

**Norme** (`disciplinare.stato_norme`): si confrontano con la libreria normativa di AURA (`norme_atti`, `norme_articoli_versioni`). Tre risposte: in
vigore, non più in vigore (con la data), non verificata. Le norme tecniche (UNI, CEI, EN, ISO) e gli atti che non sono in libreria sono sempre
«non verificata». Quelle non più in vigore sono segnate anche nel documento.

**Word**: si importa un documento diviso ai titoli (stili Titolo 1, 2…; .doc e .odt passano dal convertitore), con anteprima. Il documento esce sulla
carta intestata dell'ente: si compone in ODT come gli atti e si converte in .docx.

**Modello interno**: scrive una bozza senza norme né numeri (`common/prompt/disciplinare_*.md`); se ne contiene lo dice la nota del testo.

**Nel repository** ci sono solo quattro testi di esempio scritti per AURA, senza norme, segnati «da verificare»: nessun testo di capitolati altrui.

## Congruità dell'offerta

**Principio**: AURA mette in fila i numeri, segnala le differenze e prepara le domande. Non scrive mai che un'offerta è anomala o non congrua: valuta
il RUP. Un test controlla che quelle parole non compaiano nei risultati.

**Dati**: progetto (importo con la manodopera e senza la sicurezza, manodopera, sicurezza, spese generali %, utile %), presi dal contratto o da un
computo con la loro fonte e modificabili; offerta (ribasso, importo, manodopera, oneri aziendali, materiali, noli, subappalti, altri costi, spese
generali e utile dichiarati, CCNL); ore e costo orario per qualifica; giustificazioni voce per voce, per unità di misura.

**Conti** (`congruita.calcola`, in `Decimal`)
- importo offerto = importo × (1 − ribasso). Predefinito sull'importo con la manodopera; in alternativa sul resto. Se l'importo dichiarato non torna, si
  dice la differenza e se tornerebbe con l'altra base;
- resta per spese generali e utile = importo offerto − costi dichiarati; meno le spese generali dichiarate = utile. Un costo non dichiarato non vale zero:
  il conto dice che cosa manca;
- progetto: costi = importo ÷ ((1 + spese generali) × (1 + utile)), per confrontare il margine;
- la sicurezza del PSC è fuori da ricavi e costi.

**Che cosa si segnala**: manodopera inferiore al progetto (quella maggiore si dice, ma non genera domande), costi oltre il ricavo, margine inferiore al
progetto, utile negativo o diverso da quello dichiarato, voci che non sommano, manodopera di voce inferiore, ore per costo orario diverse dalla
manodopera, costo orario sotto il riferimento, CCNL diverso. Ogni segnalazione che serve porta una spiegazione da chiedere, con il riferimento.

**Minimi salariali**: AURA ha l'elenco dei CCNL (`common/ccnl`) e non le tabelle retributive. Il costo di riferimento lo scrive l'utente con la fonte; senza,
AURA dice «non verificati».

**Excel**: il modello scaricato ha i dati di gara già scritti e le celle gialle per l'operatore; quando torna, AURA lo legge, tiene i suoi dati di gara e
avvisa se nel foglio sono cambiati. La lettura non salva.

**Lettera**: bozza sulla carta intestata con le spiegazioni scelte, termine fino a 15 giorni, senza firma e senza protocollo.

**Norme** (31/12/2026): art. 110 letto su codiceappalti.it (testo con le modifiche del D.Lgs. 209/2024); art. 41, c. 14, e art. 108, c. 9, dai passi riportati in
un parere ANAC (precontenzioso UPREC/PRE/784/2023) e negli estratti di una ricerca; sulla base del ribasso anche la sintesi giornalistica di Cons. Stato, sez. V,
n. 5732/2026. Non letti su Normattiva. Non verificato: se e come la verifica si applica agli affidamenti diretti.
