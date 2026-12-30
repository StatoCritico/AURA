# Guida delle macro di AURA

Una macro è un elenco di istruzioni che AURA esegue al posto tuo: legge i dati, ti fa le domande che servono, scrive, prepara tabelle e file. Lavora con i tuoi permessi: non può fare niente che tu non possa fare con il mouse.

Non serve saper programmare. Il modo più semplice di cominciare è aprire una procedura già pronta, duplicarla e cambiarla.

## La prima macro

```aura
procedura mie.sedi_senza_indirizzo
titolo "Sedi senza indirizzo"
descrizione "Elenca le sedi a cui manca l'indirizzo."
pagine patrimonio.sedi
permesso mostra

esegui patrimonio.elenco percorso {tabella: "sedi"} parametri {per_pagina: 1000} come sedi
imposta vuote = filtra(sedi.righe, "indirizzo", nullo)
tabella vuote titolo "Senza indirizzo" colonne {"Codice": "codice", "Sede": "denominazione"}
mostra "Sono {{lunghezza(vuote)}} su {{sedi.totale}}."
```

Riga per riga:

- `procedura` dà un codice alla macro: lettere minuscole, cifre, `_` e punti;
- `titolo` e `descrizione` sono ciò che si legge nell'elenco;
- `pagine` dice in quali pagine compare; `permesso` quale permesso serve lì (`mostra` se la macro legge soltanto, `usa` se scrive);
- `gruppi amministrativi`, facoltativo, fa vedere la macro condivisa solo a chi è in quei gruppi (e ad Admin): il nome è quello del gruppo in minuscolo, con `_` al posto degli spazi;
- `esegui` fa un'operazione di AURA e mette il risultato in una **variabile**, qui `sedi`;
- `imposta` calcola qualcosa; `tabella` e `mostra` fanno vedere il risultato.

## Le regole di scrittura

- Una istruzione per riga. Dentro le parentesi si può andare a capo.
- Tutto ciò che segue `#` è un commento e non conta.
- I testi stanno tra virgolette doppie: `"così"`. Per una virgoletta dentro un testo si scrive `\"`.
- In un testo, tra `{{` e `}}` si mette un valore: `"Sede {{codice}}"`.
- I nomi delle variabili li scegli tu, senza spazi: `sede`, `data_inizio`.

## Fare domande

La macro si ferma e aspetta la risposta. Puoi chiudere il browser e riprendere più tardi.

```aura
procedura mie.domande
titolo "Prova delle domande"
pagine strumenti.macro

chiedi nome testo "Come si chiama il lavoro?" obbligatorio massimo 100
chiedi importo numero "Importo in euro" minimo 0 predefinito 1000
chiedi giorno data "Data di inizio" predefinito oggi() minimo "2020-01-01"
chiedi urgente si_no "È urgente?" predefinito falso
chiedi note testo_lungo "Note" aiuto "Facoltative"
chiedi sigla testo "Sigla" formato "^[A-Z]{2,4}$" aiuto "Da due a quattro lettere maiuscole"
scegli colore "Di che colore?" da ["verde", "giallo", "rosso"] obbligatorio
mostra "{{nome}}: {{euro(importo)}} dal {{data_it(giorno)}}, {{colore}}, urgente: {{urgente}}"
```

- I tipi sono `testo`, `testo_lungo`, `numero`, `data`, `si_no`.
- Le opzioni si scrivono in fondo, nell'ordine che vuoi: `obbligatorio`, `predefinito …`, `aiuto "…"`, `minimo …`, `massimo …`, `formato "…"` (la forma precisa di un codice). Per un testo, minimo e massimo sono caratteri.
- Una domanda facoltativa lasciata vuota vale `nullo`.

`scegli` fa scegliere da un elenco, anche letto da AURA:

```aura
procedura mie.scelta
titolo "Scegli una sede"
pagine patrimonio.sedi
permesso mostra

esegui patrimonio.elenco percorso {tabella: "sedi"} parametri {ordina: "codice", per_pagina: 1000} come sedi
scegli sede "Quale sede?" da sedi.righe etichetta "{{voce.codice}} – {{voce.denominazione}}" obbligatorio
mostra "Hai scelto {{sede.denominazione}}, in {{se_vuoto(sede.indirizzo, "un indirizzo che manca")}}."
```

- `voce` è ogni riga dell'elenco: serve a scrivere l'`etichetta`.
- Senza `valore` ottieni la riga intera (`sede.codice`, `sede.id`…); con `valore "id"` solo quel campo.
- Con `multiplo` se ne scelgono più d'una e il risultato è un elenco.

`carica documento "Il foglio" tipi "xlsx, csv" obbligatorio` chiede un file. `conferma "Procedo?"` si ferma: con Annulla la macro finisce. `conferma "Aggiungo anche la nota?" come risposta` mette vero o falso in `risposta` e va avanti. `istruzione "…"` dice che cosa fare a mano nella pagina e aspetta «Fatto».

## Le operazioni di AURA

`esegui` seguito dal nome dell'operazione. I nomi si cercano nel **catalogo**, accanto all'editor: dice che cosa fa ogni operazione, quali campi vuole e quali sono obbligatori.

```
esegui patrimonio.modifica percorso {tabella: "sedi", id_: sede.id} corpo {note: "Controllata"} come nuova
```

- `percorso`: i pezzi dell'indirizzo (quale tabella, quale riga);
- `parametri`: filtri e opzioni di una lettura;
- `corpo`: i dati da scrivere;
- `modulo` e `file`: per le operazioni che ricevono un file, per esempio `file {file: documento}`;
- `come nome`: dove mettere la risposta.

Le tabelle di Patrimonio, Manutenzione, Energia, Affitti e Prevenzione incendi si leggono tutte con `patrimonio.elenco`; per filtrare: `parametri {"f.ambito_id": 1, q: "ospedale"}`. Il risultato ha `righe` e `totale`.

**Conferme.** Prima di eliminare, spedire, pubblicare o sostituire dati in blocco AURA si ferma sempre e mostra che cosa sta per fare, anche se la macro non lo prevede. Non si può togliere.

**A mano.** Firme, approvazioni, password, chiavi, permessi e riservatezza non si fanno con una macro. Si porta l'utente nel posto giusto:

```aura
procedura mie.firma
titolo "Apri i referenti"
pagine manutenzione.referenti
permesso mostra

apri "manutenzione.referenti"
istruzione "Controlla chi deve firmare, poi premi «Fatto»."
mostra "Bene."
```

**File.** Se un'operazione produce un file, `scarica file_ottenuto "Elenco sedi"` lo dà all'utente.

**Lavori lunghi.** Certi lavori li fa AURA in sottofondo. `attendi` ripete una lettura finché non sono pronti:

```
attendi strumenti.stato_conversione percorso {lavoro_id: lavoro.id} come lavoro finche lavoro.stato = "COMPLETATA" ogni 5 massimo 600
```

## Decidere e ripetere

```aura
procedura mie.decidere
titolo "Decidere e ripetere"
pagine strumenti.macro

imposta importi = [100, 250.5, 40]
imposta totale = 0
per ogni x in importi
  imposta totale = totale + x
fine
se totale > 300 e lunghezza(importi) = 3
  mostra "Tanto: {{euro(totale)}}"
altrimenti se totale > 100
  mostra "Abbastanza"
altrimenti
  mostra "Poco"
fine
imposta n = 3
mentre n > 0
  imposta n = n - 1
fine
```

- `se … altrimenti se … altrimenti … fine`; confronti `=`, `!=`, `<`, `<=`, `>`, `>=`; parole `e`, `o`, `non`, `in`.
- `per ogni x in elenco … fine` ripete per ogni voce; `mentre condizione … fine` finché la condizione è vera. Al massimo 5.000 giri.
- Un campo di una riga: `sede.codice`. La prima voce di un elenco: `elenco[0]`. Un campo che non c'è vale `nullo`.
- Per cambiare un campo: `imposta sede = con(sede, {note: "nuove"})`. Per aggiungere a un elenco: `imposta elenco = elenco + [voce_nuova]`.

## Quando qualcosa va storto

Se un'operazione non riesce la macro si ferma e dice perché; con «Riprova» riparte da quel punto. Per andare avanti lo stesso:

```aura
procedura mie.prova_errore
titolo "Errori previsti"
pagine strumenti.macro

prova
  esegui patrimonio.scheda percorso {tabella: "sedi", id_: 999999} come sede
  mostra "Trovata"
se errore
  avviso "Non c'è: {{errore.messaggio}} (codice {{errore.stato}})"
fine
termina "Finito lo stesso."
```

`fallisci "motivo"` ferma la macro con un errore; `termina "messaggio"` la chiude prima del tempo.

Se il server si ferma proprio durante una scrittura, alla ripresa la macro chiede di controllare se è stata fatta e di scegliere **Ripeti** o **Salta**: una scrittura non si ripete mai da sola.

## Una macro dentro l'altra

`chiama` esegue un'altra procedura; `restituisci` ne dà il risultato. `parametri` elenca i valori che riceve.

```
chiama mie.calcola_iva con {importo: 100} come totale
```

```aura
procedura mie.calcola_iva
titolo "Importo con IVA"
pagine strumenti.macro
parametri importo

se vuoto(importo)
  chiedi importo numero "Importo" obbligatorio
fine
imposta totale = arrotonda(importo * 1.22, 2)
mostra "Con IVA: {{euro(totale)}}"
restituisci totale
```

## Le funzioni

| Per | Funzioni |
|---|---|
| elenchi | `lunghezza(e)`, `vuoto(e)`, `primo(e)`, `ultimo(e)`, `filtra(e, "campo", valore)`, `trova(e, "campo", valore)` la prima voce giusta, `estrai(e, "campo")` i valori di un campo, `ordina(e, "campo")` (`ordina(e, "campo", vero)` dal più grande), `unici(e)`, `contiene(e, valore)` |
| conti | `somma(e, "campo")`, `massimo(e, "campo")`, `minimo(e, "campo")`, `arrotonda(n, cifre)`, `assoluto(n)`, `numero("1.234,50")`, `intero(n)`, `euro(n)` |
| testi | `maiuscolo(t)`, `minuscolo(t)`, `spazi(t)` toglie quelli in più, `unisci(e, ", ")`, `dividi(t, ";")`, `contiene(t, "parola")`, `testo(v)` |
| date | `oggi()`, `adesso()`, `anno(d)`, `aggiungi_giorni(d, 30)`, `aggiungi_mesi(d, 6)`, `giorni_fra(a, b)`, `data_it(d)` in giorno/mese/anno |
| oggetti | `chiavi(o)`, `con(o, {campo: valore})`, `se_vuoto(a, b)` b se a manca |

```aura
procedura mie.funzioni
titolo "Qualche funzione"
pagine strumenti.macro

imposta spese = [{voce: "a", euro: 10}, {voce: "b", euro: 32.5}]
mostra "Totale {{euro(somma(spese, "euro"))}}, la più alta {{massimo(spese, "euro")}}"
mostra "Fra sei mesi è il {{data_it(aggiungi_mesi(oggi(), 6))}}"
mostra unisci(estrai(ordina(spese, "euro", vero), "voce"), " poi ")
```

## Consigli

- Premi **Controlla** prima di avviare: segnala riga e colonna di ogni errore.
- Mostra sempre che cosa stai per scrivere e chiedi `conferma` prima di una serie di modifiche.
- Leggi solo ciò che serve: con i filtri la macro è più veloce e non supera i limiti di memoria.
- Non scrivere mai password o codici di accesso in una macro.
- I file di un'esecuzione restano 7 giorni, le esecuzioni 90.
