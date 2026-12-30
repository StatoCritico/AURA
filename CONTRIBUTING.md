# Regole di sviluppo

Regole che valgono per ogni modifica di AURA. Le verifiche automatiche dicono quale regola manca.

## Schede e procedure guidate

`BarraSchede` e `BarraSecondaria` dicono da sole ad AURA quale pagina è aperta, sottoschede comprese: da lì dipendono le procedure
proposte dal pulsante «Procedure» e l'istruzione `apri` delle macro (`progettazione/aura_macro.md`). Una `TabBar` semplice in una pagina va
avvolta in `SegnaSchede(etichette: [...], child: TabBar(...))`. Un gruppo di schede che non è una voce del menu va aggiunto in
`frontend/src/lib/ui/percorsi_pagine.dart`.

## Ogni tabella si scarica

Ogni finestra che mostra una tabella, o un elenco che di fatto è una tabella (righe con più dati), permette di
scaricarla in **Excel (.xlsx)**, **LibreOffice/OpenOffice (.ods)** e **CSV** a chi ha il permesso «Usa» sulla voce.
Con «Mostra» il pulsante resta visibile ma disattivato, e l'API risponde 403.

Come si fa:

- **Interfaccia**: `ScaricaTabella` (`frontend/src/lib/ui/scarica_tabella.dart`), un menu «Scarica» uguale ovunque. Con un
  elenco di oggetti dell'API basta `ScaricaTabella.mappe(titolo:, elenco:, colonne: {'Titolo': 'campo', ...})`.
  `TabellaScheda` e `GrigliaPatrimonio` lo hanno già. La voce del menu e il permesso si ricavano dalla scheda aperta
  (`PermessoScheda`); fuori dalle voci del menu (menu dell'utente) si indica `voce: 'home'`.
- **Visibili o tutte**: se a video c'è solo una parte delle righe, «Scarica» chiede quali (`limite` e `totale` in `.mappe`, `tutte`,
  `tutteLePagine`; lato API `limite_righe` in `api/src/web.py`, che con `?righe=tutte` toglie il taglio).
- **Tutte le righe**: altrimenti si scaricano tutte quelle che corrispondono ai filtri. Se l'elenco è
  impaginato o limitato dal server si usa `ScaricaTabella.server` con un'esportazione dell'API che accetta
  `formato=xlsx|ods|csv` (`allegato_foglio` in `api/src/web.py`, con il controllo `usa`).
- **Valori**: numeri come numeri, date in ISO come arrivano dall'API, codici (CIG, matricole, telefoni) come testi.
- **Formule**: i testi che cominciano con `=`, `+`, `-`, `@` non diventano mai formule: ci pensa
  `common/patrimonio/fogli.py`, da usare per ogni foglio nuovo.
- **Persone**: gli elenchi di RUP e utenti li scarica solo l'amministratore (`vociSoloAdmin` e `VOCI_SOLO_ADMIN`, o
  `persone: true` per gli elenchi fuori da quelle voci). Chi ha «Usa» li vede e li modifica.
- **Mai** password, token, chiavi o codici di accesso, nemmeno in parte.

Restano fuori i moduli da compilare, le scelte di una voce, le anteprime dei file importati, i menu e le pagine pubbliche
senza accesso. Ogni eccezione ha il suo motivo in `frontend/src/test/scarica_tabella_test.dart`: quel test fallisce se un
file nuovo ha una tabella o un elenco senza `ScaricaTabella` e senza un motivo scritto.

## Ogni tabella ha i comandi di Excel

- Tabelle modificabili: `TabellaScheda` o `GrigliaPatrimonio`, che hanno già barra, tasto destro, tastiera, filtro e trascinamento.
- Tabelle di sola lettura: `TabellaLettura(DataTable(...))` (`ui/comune/tabella_lettura.dart`) al posto della sola `DataTable`.
- Il doppio clic non apre mai una scheda: entra nella cella. La scheda si apre con «Vai a scheda», in alto e nel tasto destro.
- Dettagli in `progettazione/aura_tabelle.md`.

## Ogni pagina ha un indirizzo

- Le schede si fanno con `BarraSchede` o `BarraSecondaria`: si iscrivono da sole al percorso `/vai/...`. Una barra diversa va dentro `BarraNelPercorso`.
- Una tabella con la scheda della riga va dentro `SchedaNelPercorso` (le due tabelle comuni lo fanno già).
- Le e-mail scrivono il collegamento con `common.collegamenti.pagina(indirizzo, voce, *schede, id=)`, mai a mano.
- `test/collegamenti_test.dart` percorre tutto il menu. Cambiando una scheda si riscrive l'elenco: `AURA_SCRIVI_COLLEGAMENTI=1 flutter test test/collegamenti_test.dart`.
- Rinominare una scheda cambia il suo indirizzo: se è già in un'e-mail, si aggiunge l'alias in `home_shell.dart` (`_arriva`).
- I test di Flutter girano anche nella costruzione dell'immagine, dove c'è solo `frontend/src`: un file di fuori (`../../...`) si legge solo se c'è. Prima di
  pubblicare si provano su una copia della sola cartella `frontend/src`.
