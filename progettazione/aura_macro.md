# Macro e procedure guidate (26/12/2026)

Richiesta dell'utente (26/12/2026): un linguaggio macro per eseguire operazioni preprogrammate in tutte le pagine e le funzioni di AURA, importazioni
guidate e configurazione comprese, con pause che chiedono all'utente un dato scritto, una scelta o un file; in ogni voce di menu principale, secondaria e
sottomenu da 3 a 10 procedure già pronte, proposte dall'assistente ed eseguite in modo guidato e, per quanto possibile, automatico.

Questo documento è il **contratto** fra motore, interfaccia, procedure e assistente. Chi trova un punto che non regge lo segnala e lo corregge qui.

## Principi

1. **La macro usa l'API di AURA con la sessione di chi la avvia.** Ogni operazione passa dalle stesse rotte, con gli stessi permessi, controlli e registri di
   un clic. Una macro non può fare niente che l'utente non possa fare a mano. Una rotta nuova è utilizzabile subito, senza scrivere altro.
2. **Interprete sul server**, un solo motore in `common/macro/`. Lo stato (istruzione, variabili) si salva a ogni passo: chiudendo il browser si riprende.
   Avanza solo su richiesta del browser dell'utente (`avanza`): nessuna macro gira senza una persona collegata.
3. **Tre classi di operazioni** (`common/macro/sicurezza.py`):
   - `libera`: letture e scritture ordinarie;
   - `conferma`: eliminazioni, invii di e-mail, pubblicazioni, invii a sistemi esterni, sostituzioni in blocco. Il motore si ferma **sempre** e mostra che cosa sta
     per fare, anche se la macro non lo prevede; dentro un ciclo si può confermare l'elenco intero in una volta, mai per le volte future;
   - `a_mano`: firme, approvazioni e validazioni, accettazioni, password, chiavi, secondo fattore, permessi di gruppi e utenti, controlli di riservatezza e registri.
     La macro non le esegue: porta alla pagina (`apri`) e si ferma con `istruzione`.
4. **L'assistente propone, l'utente avvia.** Il modello sceglie una procedura o ne scrive una bozza controllata dal parser; non la esegue mai da solo.
5. Le credenziali non passano mai dalle variabili di una macro.

## Il linguaggio (file `.aura`)

Una istruzione per riga; `#` inizia un commento; parole chiave senza distinzione di maiuscole; blocchi chiusi da `fine`; un'espressione tra parentesi
`( [ {` può andare a capo. I testi sono tra virgolette doppie e possono contenere `{{espressione}}`.

```
procedura patrimonio.sedi.apri_cantiere
titolo "Registra una sede in costruzione"
descrizione "Crea la sede, la segna in costruzione e la tiene fuori dalle rendicontazioni."
pagine patrimonio.sedi, patrimonio
permesso usa
durata 3

apri "patrimonio.sedi"
esegui patrimonio.voci percorso {tabella: "ambiti"} come ambiti
scegli ambito "Ambito" da ambiti valore "id" etichetta "{{voce.etichetta}}" obbligatorio
chiedi codice testo "Codice" obbligatorio formato "^[1-9][A-Z0-9]{3}$" aiuto "Quattro caratteri: numero dell'ambito e tre lettere"
chiedi nome testo "Denominazione" obbligatorio
conferma "Creo la sede {{codice}} – {{nome}}?"
esegui patrimonio.crea percorso {tabella: "sedi"} corpo {codice: codice, denominazione: nome, ambito_id: ambito} come sede
mostra "Sede {{codice}} creata."
```

(I nomi delle operazioni e dei campi dell'esempio sono indicativi: valgono quelli del catalogo.)

### Intestazione
`procedura <codice>` (minuscole, cifre, `_`, `.`), `titolo`, `descrizione`, `pagine <chiave>, <chiave>…`, `permesso usa|mostra`, `durata <minuti>`. Più procedure in
un file: ognuna comincia con `procedura`. Una predefinita senza `pagine` è interna: si usa solo con `chiama` e non compare negli elenchi. Facoltativo `parametri nome, nome`: valori che chi chiama può passare (con `chiama`, o proposti dall'assistente): se
una `chiedi`/`scegli` ha il nome di un parametro ricevuto, il valore diventa il predefinito, da confermare. Facoltativo `gruppi <codice>, <codice>` (30/12/2026): la procedura la vedono solo Admin
e chi è in quei gruppi, per ciò che spetta a un gruppo e non a un permesso (`gruppi amministrativi`); per gli altri non esiste (elenchi, ricerca, Chat AI, avvio, `chiama`). Il
controllo è `auth.gruppi.nei_gruppi`, lo stesso che usa la rotta. Sulle macro proprie non conta, su quelle condivise sì.

**Pagine**: chiave della voce di menu (`patrimonio`, `patrimonio.sedi`); per i sottomenu chiave + `#` + etichetta esatta della sottoscheda (`energia.arera#Indagini`), ancora
`#` per un livello in più. Le chiavi con spazi vanno tra virgolette.

### Istruzioni

| Istruzione | Effetto |
|---|---|
| `apri "<pagina>"` | il browser va alla pagina; non ferma la macro |
| `mostra "<testo>"`, `avviso "<testo>"` | riga nel riquadro |
| `tabella <lista> [titolo "…"] colonne {"Titolo": "campo", …}` | tabella nel riquadro, scaricabile |
| `chiedi <nome> <tipo> "<etichetta>" [opzioni]` | **pausa**: `testo`, `testo_lungo`, `numero`, `data`, `si_no`. Opzioni: `obbligatorio`, `predefinito <espr>`, `aiuto "…"`, `minimo <n>`, `massimo <n>`, `formato "<regex>"` |
| `scegli <nome> "<etichetta>" da <lista> [valore "campo"] [etichetta "{{voce.x}}"] [multiplo] [obbligatorio] [predefinito …] [aiuto "…"]` | **pausa**: scelta con ricerca. Senza `valore` il risultato è la voce intera |
| `carica <nome> "<etichetta>" tipi "xlsx, csv" [multiplo] [obbligatorio] [aiuto "…"]` | **pausa**: file dell'utente |
| `conferma "<testo>"` | **pausa**: Continua / Annulla. Annulla termina la macro; `conferma "…" come <nome>` mette vero o falso e prosegue |
| `istruzione "<testo>"` | **pausa**: cosa fare a mano nella pagina, pulsante «Fatto» |
| `esegui <operazione> [percorso {…}] [parametri {…}] [corpo {…}] [modulo {…}] [file {…}] [come <nome>]` | una rotta dell'API. `parametri` = query, `modulo` = campi multipart, `file` = {campo: variabile di carica} |
| `attendi <operazione> … come <nome> finche <condizione> [ogni <s>] [massimo <s>]` | ripete una lettura finché la condizione è vera (lavori del worker). Allo scadere: errore |
| `scarica <variabile> ["nome"]` | dà all'utente un file ottenuto con `esegui` |
| `imposta <nome> = <espr>` | variabile |
| `se <espr>` … `altrimenti se <espr>` … `altrimenti` … `fine` | |
| `per ogni <nome> in <lista>` … `fine`; `mentre <espr>` … `fine` | al più 5.000 giri |
| `prova` … `se errore` … `fine` | la variabile `errore` ha `messaggio` e `stato` |
| `chiama <procedura> [con {…}] [come <nome>]` | sottoprocedura; `restituisci <espr>` ne dà il valore |
| `termina ["<testo>"]`, `fallisci "<testo>"` | fine, fine con errore |

### Espressioni
Testi, numeri (`1.5`), `vero`, `falso`, `nullo`, liste `[…]`, oggetti `{chiave: valore}`; `a.b`, `a[0]` (campo assente = `nullo`); `+ - * /`, `= != < <= > >=`, `e`, `o`, `non`, `in`.
Funzioni: `lunghezza, vuoto, primo, ultimo, filtra(lista, "campo", valore), trova(lista, "campo", valore), estrai(lista, "campo"), ordina(lista, "campo"), unici, somma(lista, "campo"),
massimo, minimo, unisci(lista, "sep"), dividi, contiene, maiuscolo, minuscolo, spazi, testo, numero, intero, arrotonda(n, cifre), assoluto, oggi(), adesso(), anno(d), aggiungi_giorni(d, n),
aggiungi_mesi(d, n), giorni_fra(a, b), data_it(d), euro(n), chiavi(o), con(o, {…}), se_vuoto(a, b)`. Nessun accesso a file, rete, Python.

## Operazioni
Il nome è l'endpoint Flask (`<blueprint>.<funzione>`). `common/macro` non dipende da Flask: il catalogo lo costruisce l'API (`api/src/macro_catalogo.py`) da `url_map`, docstring e, leggendo il
codice con `ast`, dai modelli passati a `corpo()`, `parametri()`, `modulo()` e dai campi di `file_caricato()`. Per ogni operazione: metodo, percorso, descrizione, campi, voci richieste, classe.
Esecuzione: chiamata WSGI interna alla stessa app con i cookie e le intestazioni della richiesta dell'utente (la vista `avanza` è sincrona: le viste async girano sul `CicloAsync`).
Risposta JSON → variabile; file → allegato dell'esecuzione (`{file, nome, dimensione, mime}`); 4xx/5xx → errore della macro con il messaggio dell'API.

## API (`/api/v1/macro`)

| Rotta | Che cosa |
|---|---|
| `GET /procedure?pagina=<chiave>` | `{procedure: [Procedura]}` della pagina (nell'ordine consigliato), quelle visibili all'utente; senza `pagina` tutte |
| `GET /procedure/<codice>` | Procedura con `sorgente` e `passi` (testi leggibili) |
| `POST /controlla` `{sorgente}` | `{valida, errori: [{riga, colonna, messaggio}], passi: [{riga, testo}], operazioni: [{nome, classe}]}` |
| `POST /procedure`, `PUT /procedure/<codice>`, `DELETE /procedure/<codice>` | macro proprie; `condivisa: true` (visibile a tutto l'ente) solo per l'amministratore. Le predefinite non si modificano: si duplicano |
| `GET /operazioni?testo=&voce=` | catalogo |
| `GET /guida` | la guida del linguaggio, Markdown |
| `POST /esecuzioni` `{codice}` o `{sorgente}`, `valori?` | crea l'esecuzione (stato `pronta`) |
| `GET /esecuzioni`, `GET /esecuzioni/<id>` | proprie; con `?dopo=<n>` solo gli eventi nuovi |
| `POST /esecuzioni/<id>/avanza` `{risposta?}` | va avanti fino a una pausa, alla fine o a 20 secondi. `risposta` = valore della richiesta aperta |
| `POST /esecuzioni/<id>/file` (multipart `file`) | carica per la richiesta aperta: `{file, nome, dimensione}`; la risposta è l'elenco dei `file` |
| `GET /esecuzioni/<id>/file/<file>` | scarica |
| `POST /esecuzioni/<id>/annulla` | |

`Procedura` = `{codice, titolo, descrizione, pagine, permesso, durata, gruppi, origine: "predefinita"|"mia"|"condivisa", eseguibile, motivo, conferme, a_mano}`.

`Esecuzione` = `{id, codice, titolo, stato, istruzione, istruzioni, eventi, richiesta, errore, creata_il, aggiornata_il}`; `stato`: `pronta`, `in_corso` (il browser richiama `avanza`), `in_attesa` (c'è una
`richiesta`), `da_verificare`, `conclusa`, `errore`, `annullata`.
Evento = `{n, tipo, …}`: `messaggio {testo}`, `avviso {testo}`, `apri {pagina}`, `operazione {testo, esito: "ok"|"errore", metodo}`, `tabella {titolo, colonne: [{titolo, campo}], righe}`, `file {file, nome, dimensione}`, `risposta {etichetta, testo}`, `fine {testo}`.
Richiesta = `{id, tipo, nome, etichetta, aiuto, obbligatorio, predefinito, …}` con tipo `testo|testo_lungo|numero|data|si_no|scelta|file|conferma|istruzione`; `scelta` ha `opzioni: [{valore, etichetta}]` (`valore` = indice) e `multiplo`; `file` ha
`tipi` e `multiplo`; `conferma` ha `testo`, `pericolo` (operazione di classe `conferma`) e `dettagli: [..]`; `istruzione` ha `testo`. Rispondendo si manda anche `richiesta_id`: una risposta a una richiesta vecchia è rifiutata (409).

Precisazioni (26/12/2026, tappa 2):
- `avanza` riceve `{richiesta_id, risposta, dopo?}`. Risposte: testo, numero, `"AAAA-MM-GG"`, vero/falso, indice o lista di indici, lista di `file`, vero per `istruzione`; vuoto = null. Una risposta sbagliata è 422 e la domanda resta
  aperta. In `errore` si manda `"riprova"` (409 se riprovare non serve o rifarebbe una scrittura); in `da_verificare` `"ripeti"` o `"salta"`, con una `richiesta` di tipo `verifica` che dice che cosa era in corso.
- Esecuzione ha anche `attesa`: secondi da aspettare prima di richiamare `avanza` quando un `attendi` aspetta il worker. Evento `operazione` ha anche `operazione` (nome); in un ciclo lungo, dopo 20 uguali, una riga ogni 100.
- `valori` vale come proposta per ogni domanda con lo stesso nome, anche senza `parametri`; per `scegli` si cerca anche nelle etichette (una sola corrispondenza). Con `parametri` il valore è anche subito una variabile.
- Un'operazione libera chiede conferma se la richiesta porta `conferma`, `forza`, `sostituisci`, `elimina`, `modalita: "applica"` o `valido_al`. Una rotta nuova che scrive nasce `conferma` finché non è esaminata in `sicurezza.py`.
- Chiedono conferma anche i campi che da soli rendono delicata un'operazione ordinaria (`_DELICATI` in `sicurezza.py`): cambio del RUP di un contratto, e-mail o disattivazione
  di un RUP, proposta di eliminare un obiettivo, file buttato. La finestra dice che cosa succede davvero: `SE_SCRIVE` in `nomi.py` per le importazioni che senza `conferma` sono
  un'anteprima. Le frasi dell'attestazione del RUP (`conferme` di un gruppo da firmare) valgono come una dichiarazione: solo nella pagina.
- `eseguibile` guarda anche le rotte chiamate (`api/src/macro_permessi.py`): voci, ruoli interni e moduli presi dai decoratori, fuori da `prova`. Se manca qualcosa la procedura non si avvia e
  `motivo` dice che cosa. Un controllo scritto nel corpo di una rotta si aggiunge a mano in `_NEL_CORPO`.
- Se una lettura ha più righe di quelle arrivate e la macro non guarda `totale`, il motore lo scrive fra gli avvisi.
- In `da_verificare` la risposta deve portare il `richiesta_id` della domanda mostrata, come tutte le altre.
- Una procedura che conta da sola righe di una sede per un documento ufficiale usa `prevenzione_incendi.comune.senza_cantieri` (o lo stesso filtro): le tabelle di `patrimonio.elenco`
  contengono anche le sedi in costruzione.
- In un ciclo `per ogni` la conferma elenca anche i giri che restano, se si conoscono già: vale per quelle richieste identiche e finisce con il ciclo.
- **Permessi** (30/12/2026): ogni voce principale ha in fondo, nei Gruppi e nei Singoli utenti, la riga «Macro» (`<voce>.macro`, `RIGHE_MACRO` in `common/gruppi.py`). «Inattivo» = in quella voce niente
  pulsante e niente procedure (elenchi, ricerca, Chat AI, avvio: lo decide l'API); «Mostra» = solo quelle con `permesso mostra`; «Usa» = tutte. Una procedura su pagine di voci diverse vale se
  una delle sue voci lo permette. Restano i permessi delle pagine e delle rotte. AURA-Home non ha la riga: le procedure che stanno solo lì si vedono con almeno una riga attiva; per quelle
  che hanno anche altre pagine contano le altre. Una riga nasce «Usa» se il gruppo vede la voce, «Inattivo» altrimenti e per Visitatori. La scelta sulla voce principale la cambia insieme
  alle schede, ma non la fa diventare «Misto» né fa comparire la voce nel menu.
- `strumenti.macro` è la riga di Strumenti ed è anche la scheda: «Usa» per scrivere, provare ed eseguire le macro proprie. Le bozze dell'assistente (`POST /macro/bozza`) le chiede chi ha «Usa» su `atti.macro`.
- `?pagina=a.b#c#d` cerca `a.b#c#d`, `a.b#d`, `a.b#c`, `a.b`, `a`.
- `apri` vuole una pagina scritta fissa. Campi e classi di ogni operazione: `common/macro/dati/operazioni.md` (`python3 api/src/macro_catalogo.py --scrivi` dopo aver cambiato le rotte: un test lo controlla).
- Una sola `avanza` alla volta per esecuzione (409), al più 3 insieme per utente. Limiti in `common/macro/limiti.py`: 5.000 giri, 4 milioni di caratteri di variabili, file `UPLOAD_MAX_MB` l'uno e 10 volte in tutto.
- Stato e variabili cifrati con `CHIAVE_CIFRATURA`; a esecuzione finita le variabili si buttano. Password, token e chiavi si tolgono dalle risposte e non si possono mandare. Non si mandano nemmeno i campi `dichiara_*`: sono dichiarazioni della persona, si spuntano nella pagina.

**Interruzioni**: prima di una scrittura si salva «in corso»; se il processo cade, alla ripresa lo stato è `da_verificare` e l'utente sceglie Ripeti o Salta: una scrittura non si ripete mai da sola.

**Database** (migrazione **0230**): `macro_procedure`, `macro_esecuzioni`, `macro_file`. File nell'archivio. Esecuzioni concluse cancellate dopo 90 giorni (i file dopo 7) dal worker.

## Interfaccia
Pulsante **Procedure** accanto alla Chat AI, in ogni barra; riquadro a destra come quello della chat: le procedure della pagina aperta (sottoscheda compresa), poi l'esecuzione passo per passo. Strumenti → **Macro**
(voce `strumenti.macro`): le mie macro, editor con controllo e catalogo, esecuzioni. La Chat AI propone procedure con un pulsante «Avvia»: prima di ogni domanda fino a 10 della pagina
aperta (sottoscheda compresa), sotto una risposta al più 3.

## Procedure predefinite
`common/macro/procedure/<voce>.aura` (o più file `<voce>_*.aura`), elenco dei sottomenu in `common/macro/pagine/<voce>.yaml`:

```yaml
sottopagine:
  - pagina: "energia.arera#Indagini"
    file: energia/arera.dart
```

Ogni pagina (voci di `VOCI_MENU` + sottopagine) ha **da 3 a 10** procedure, almeno una specifica. Una procedura può stare su più pagine. Si preferiscono i lavori veri dell'ufficio: inserire, importare, controllare che cosa manca o
scade, collegare, preparare un elenco o un documento, configurare. Una scheda non modificabile ha procedure di lettura (riepiloghi, controlli, scarichi). Testi in italiano semplice, rivolti a chi usa la pagina. Nel repository
pubblico nessun nome, sede, dominio o dato dell'ente.

## Velocità
Il catalogo si legge dalla copia `operazioni.json` se ha le stesse rotte e classi dell'applicazione (altrimenti si rifà l'analisi del codice, alcuni secondi). Ogni processo dell'API legge catalogo e procedure in
sottofondo appena parte (`post_worker_init` in `gunicorn_conf.py`): la prima apertura del riquadro non aspetta.
