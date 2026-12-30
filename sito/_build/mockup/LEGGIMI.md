# Mockup di AURA per gli screenshot del sito

Replica statica (HTML, CSS, JavaScript senza dipendenze) dell'interfaccia di AURA, da cui
`../screenshot.py` fotografa tutte le immagini del sito. Riproduce il guscio dell'app Flutter
(`frontend/src/lib/ui/home_shell.dart`: colonna delle voci, barra della voce con il nome dell'ente,
menu dell'utente), le barre di schede (`BarraSchede`, `BarraSecondaria` di `ui/comuni.dart`), le tabelle
(`TabellaScheda`, griglia del Patrimonio), le schede singole, i dialoghi e le pagine di ogni voce con le
etichette, le icone, le colonne e i pulsanti del codice.

**Tutti i dati sono fittizi** (`dati.js`): ente «Azienda USL di Esempio», persone, imprese, codici
fiscali, partite IVA, sedi e contratti inventati; i comuni sono comuni reali qualsiasi. Nessuna
risorsa esterna: la mappa (ortofoto, strade, particelle, edifici, vista 3D) è disegnata in SVG da
`mappa.js`.

## File

| File | Contenuto |
|---|---|
| `index.html` | pagina unica; la navigazione è nell'hash |
| `stile.css` | Material 3 da `ColorScheme.fromSeed(0xFF1F4E79)` (palette tonale calcolata, tema chiaro), Roboto, componenti |
| `app.js` | guscio (menu laterale, barra della voce, menu utente, cassetto sul telefono), voci e schede, router, suggerimenti |
| `componenti.js` | componenti: pulsanti, campi, chip, segmenti, barre di schede, tabelle, scheda singola, dialoghi, menu |
| `pag_*.js` | pagine: `home` (anche accesso e secondo fattore), `patrimonio`, `bim`, `contratti`, `affidamenti` (Nuovi affidamenti, dialoghi CPV e CCNL, Destinatari delle e-mail, riquadri CNEL e CPV di Archivi), `atti`, `altre` (manutenzione, energia, archivi, trasparenza, strumenti), `amministrazione` |
| `mappa.js` | mappa disegnata: territorio, sede (ortofoto, particelle, contorni), 3D e «Modello» |
| `guida.js` | suggerimenti e guide delle sezioni estratti da `ui/guida.dart` |
| `icone.js` | icone Material di Google (Apache 2.0), generate da `genera_icone.py` |
| `dati.js` | dati fittizi |
| `font/` | Roboto (Apache 2.0) da `frontend/src/assets/fonts` |
| `logo_ente.svg`, `logo_ente_sfondo.svg` | logo inventato dell'ente e fondo a mattoncino (come `SfondoLogo`) |

Per aggiungere un'icona: usarla con il nome di Flutter (`ic('map_outlined')`) e rigenerare
`icone.js` con `python3 genera_icone.py <cartella del pacchetto npm @material-design-icons/svg>`
(`npm pack @material-design-icons/svg` e `tar xzf`).

## Indirizzi (hash)

`index.html#<voce>/<scheda>/<sottoscheda>?stato=<nome>&altro=valore`

Le chiavi di voci e schede sono quelle di `frontend/src/lib/stato/voci_menu.dart` (la parte dopo il
punto). Senza scheda si apre quella predefinita. Parametri comuni a tutte le pagine:

| Parametro | Effetto |
|---|---|
| `stato=menu_utente` | menu dell'utente aperto (avatar in basso a sinistra) |
| `modo=guida` | modalità guida (velo con «Guida: fai clic su una voce o su un controllo…») |
| `guida=<chiave>` | finestra della guida della sezione (chiavi di `guida.js`: `Mappa`, `Diretti`, `Dati`, `I miei atti`, `Accedi`, `Pacchetti`, `Profilo dell'ente`, `Riferimenti`, `Elenco`, `Immobili`, `Tipi di contratto`) |
| `tip=<data-ui>` | suggerimento (tooltip) fisso sotto l'elemento con quel `data-ui` |
| `proc=1`, `proc=elenco`, `proc=conferma` | pulsante «Procedure» nella barra; riquadro con le procedure di Sedi; procedura ferma sulla conferma. Le altre scene non lo mostrano ancora |
| `messaggio=<testo>` | messaggio in basso (SnackBar) |
| `stato=cassetto` | cassetto delle voci aperto (finestra sotto i 600 px: menu «hamburger») |

Larghezza della finestra: da 900 px menu con icone e nomi, da 600 a 899 solo icone, sotto 600
barra in alto con il menu a cassetto (come `MenuPrincipale.scegli`). Le barre di schede che non ci
stanno passano alle sole icone (come `BarraSchede`): Archivi e Amministrazione a 1280 px mostrano solo
le icone, a 1440 px anche i nomi.

### Pagine e stati

| Hash | Che cosa mostra |
|---|---|
| `login` | accesso: Keycloak, account di dominio, utente dell'app; `?stato=compilato`, `?stato=errore`, `?modo=locale`, `?keycloak=0` |
| `secondo_fattore` | codice dell'app di autenticazione; `?stato=attiva` (QR e chiave, prima attivazione) |
| `home` | AURA-Home; `?stato=profilo` (Il mio profilo), `?stato=richieste_mcp` (Richieste da approvare) |
| `patrimonio/mappa` | territorio con le sedi e il pannello dei livelli; `?stato=sede` (zoom sulla sede con il riquadro), `?vista=sede`, `?modo3d=3d`, `?modo3d=modello`, `?stato=menu_ambito`, `?ambito=2`, `?livelli=chiuso` |
| `patrimonio/identifica` | particelle della sede sulla mappa e pannello; `?stato=anteprima` (dialogo «Correzione di…») |
| `patrimonio/ambiti`, `comuni`, `padiglioni`, `catasto` | griglie del Patrimonio; `?sel=<riga>`; catasto `?sede=2OSP` |
| `patrimonio/sedi/<immobili\|terreni\|reddito\|dismessi>` | griglia delle sedi; `?sel=<riga>`, `?stato=modifica` (Salva (2)), `?stato=scheda&riga=2OSP` (scheda singola) |
| `patrimonio/visure/accedi` | canale e «Apri l'accesso»; `?stato=aperto` (pagina di accesso nel riquadro), `?stato=pronta` (accesso riuscito) |
| `patrimonio/visure/scarica` | sedi, documenti, scarico; `?stato=in_corso` (avanzamento ed esiti) |
| `patrimonio/visure/archivio`, `patrimonio/visure/allinea` | file archiviati di una sede; differenze da applicare al catasto |
| `patrimonio/rendicontazioni` | funzione in arrivo (scheda arancio: non configurata) |
| `affitti` | solo il Quadro, per avere la voce nel menu |
| `bim/sedi`, `bim/modelli` | sedi con il numero dei modelli; modelli della sede, `?stato=nuovo` (dialogo Nuovo modello) |
| `bim/visualizzatore` | classi e modello (`pag_bim.js`: assonometria in SVG); `?stato=proprieta`, `?stato=sezione` |
| `bim/visualizzatore?stato=lente`, `?stato=rilievo` | lente con le regole; nuvola di punti sopra il modello (`pag_bim_2.js`) |
| `bim/modelli/<cronologia\|approvazioni\|rilievi>` | versioni con le differenze; approvazioni (`?stato=dettaglio`); rilievi (`?stato=nuovo`) |
| `bim/esplora`, `bim/verifica` | ricerca con le quantità; interferenze con gli stati |
| `bim/verifica/<gruppi\|ids\|codici\|automazioni>` | matrice delle interferenze; le altre sono essenziali |
| `bim/tavole/serie`, `bim/tavole/stampe` | serie con le miniature (`FoglioBim` disegna i fogli in mm); `serie?stato=genera`, `serie?stato=editor` (spazio carta), `stampe?stato=stampa\|avanzamento\|pronti` |
| `bim/cantiere/<segnalazioni\|giornale>` | segnalazioni BCF (`segnalazioni?vista=bacheca`); giornale dei lavori |
| `bim/acdat/<collegamenti\|progetti\|documenti\|segnalazioni\|registro>` | ACDat esterni; `documenti?stato=invio` apre l'anteprima dell'invio |
| `bim/configurazione/<installazione\|aggiornamenti\|ontologia>` | configurazione (le altre sottoschede mostrano Installazione) |
| `contratti/<tipi\|codici\|tipi_ruolo\|classificazioni\|categorie>` | tabelle di riferimento |
| `contratti/contratti/<diretti\|accordi_quadro\|contratti_applicativi\|gare\|global>` | elenco dei contratti con filtri; `?sel=<riga>`, `?fase=esecuzione`, `?lettere=L,S`, `?stato=menu_fase` |
| `…?stato=scheda&riga=<codice>&tab=<dati\|cig\|ordini\|ruoli\|cronologia\|documenti\|storico\|applicativi>` | scheda del contratto (es. `contratti/contratti/contratti_applicativi?stato=scheda&riga=AQ03CA04&tab=ordini`; `applicativi` per gli accordi quadro come `AQ03`) |
| `contratti/proposte` | Nuovi affidamenti, vista del RUP (`pag_affidamenti.js`); `?cat=F\|R\|I` (altra categoria), `?stato=dl` (suggerimenti di DL e CSE), `?stato=soa`, `?stato=da_completare`; `?vista=attivatori` (Da attivare) con `&stato=simili`, `&stato=cpv` (`&tab=albero\|cerca`), `&stato=ccnl`, `&stato=creato` |
| `contratti/operatori`, `amministrazione/rup` | operatori economici; anagrafica dei RUP |
| `contratti/assistenti` | Assistenti al RUP come nella versione consegnata: caselle Contratto e Assistente al RUP, «Conferma», «Cambia», «Togli», associazioni (`?sel=3`: una «da confermare») e contratti di cui sei assistente; `?vecchia=1` vecchia vista a elenco, `?stato=scheda` (scheda dell'assistente, non corrisponde al codice consegnato) |
| `atti/miei_atti` | i miei atti; `?stato=nuovo` (dialogo Nuovo atto, `&contratto=26L03`, `&odl=1` con il menu «Ordine di lavoro»), `?stato=editor` (editor della bozza, `&esiti=1` con gli esiti dei controlli) |
| `atti/fasi`, `atti/controllo` | fasi 00-99 per gruppo; controlli successivi |
| `atti/libreria/<riferimenti\|norme\|regolamenti\|consulta>` | libreria normativa |
| `atti/modelli` | modelli e checklist |
| `atti/assistente` | `?stato=risposta` (specialistico, Prevenzione incendi, citazioni), `&fonti=1` (fonti usate aperte), `&citazione=v` o `t` (dettaglio della citazione), `?stato=sanita` (argomento Sanità con RAG e documento), `?stato=documenti` (domande sui documenti caricati), `?stato=vuota`, `?stato=attesa`, `&esterno=1` (avviso del modello esterno) |
| `manutenzione`, `energia` | elenco degli edifici e mappa; `?modo3d=2d\|3d\|modello`, `?edificio=3FOL`, `?dismessi=1` |
| `archivi/<pacchetti\|censimento_mef\|aggiornamenti\|monitor_convenzioni\|ricerca_web\|webhook\|percorsi>` | schede di Archivi (Ricerca web non configurata, in arancio) |
| `archivi/popola/<comuni\|sedi\|posizioni\|catasto\|contratti\|operatori>` | popola da banche dati |
| `archivi/server_mcp/<aura\|normattiva\|zornade\|anac\|specialistica\|siseps>` | un server MCP per scheda (SISEPS: posti letto e degenze) |
| `archivi/argomenti/<fonti\|aggiornamento>` | fonti per argomento (`?argomento=sanita`, `antincendio`…); aggiornamento notturno e distribuzione |
| `trasparenza/verifiche_anac/<analisi\|avviate>` | Verifiche ANAC |
| `trasparenza/anticorruzione/elenco` | elenco dei procedimenti; `?stato=art35` (dati per la trasparenza dell'art. 35) |
| `trasparenza/performance` | obiettivi del PIAO |
| `strumenti/da_pdf`, `strumenti/feedback`, `strumenti/macro` | strumenti; elenco delle procedure guidate |
| `amministrazione/gruppi` | matrice dei permessi Usa/Mostra/Inattivo/Misto; `?stato=destinatari` (Destinatari delle e-mail), `?aperte=patrimonio,atti`, `?pennello=usa\|mostra\|inattivo`, `?stato=menu_cella` |
| `amministrazione/accesso` | modi di accesso, Keycloak, Active Directory |
| `amministrazione/stato_servizi`, `riservatezza`, `registro_ia`, `utenti` | stato dei servizi, controllo delle uscite, registro IA, utenti |
| `amministrazione/profilo` | Profilo dell'ente con le sezioni del codice: Logo, Caratteristiche dell'amministrazione, Assistenza agli utenti, Messaggio nella pagina iniziale, Territorio (`ui:sezione-territorio`), Dichiarazione di accessibilità |
| `amministrazione/<strutture\|percorsi\|rag\|posta\|dati_atti\|pacchetti>` | altre schede di Amministrazione |

## Attributi `data-ui` (selettori stabili)

Nelle scene si scrivono `ui:<nome>` (vedi `../screenshot.py`).

- Guscio: `menu-laterale`, `voce-<voce>` (es. `voce-patrimonio`), `barra-voce`, `contenuto`, `menu-utente` (avatar), `menu-utente-aperto`, `voce-richieste-mcp`, `voce-secondo-fattore`, `hamburger`, `cassetto`, `suggerimento`, `messaggio`, `finestra-guida`, `velo-guida`, `velo` (fondo dei dialoghi).
- Barre: `barra-schede`, `scheda-<chiave>` (anche nelle barre annidate: `scheda-ordini`, `scheda-scarica`…), `pulsante-guida`, `barra-secondaria`, `sottoscheda-<chiave>`, `viste`, `vista-elenco`, `vista-scheda`, `barra-visure`, `barra-scheda-contratto`, `barra-server-mcp`, `barra-libreria`, `barra-anticorruzione`, `barra-verifiche`.
- Tabelle: `tabella` (o il nome specifico: `tabella-contratti`, `tabella-ordini`, `tabella-ruoli`, `tabella-storico`, `tabella-fonti`, `tabella-registro-ia`), `griglia` (Patrimonio), `riga-<n>` (da 0), `intestazione-scheda`, `campi-scheda`, `barra-griglia`, `aggiungi-riga`, `salva-griglia`, `vai-a-scheda`.
- Home: `home`, `messaggio-benvenuto`, `da-fare`, `moduli`, `modulo-<voce>`, `dialogo-profilo`, `dialogo-richieste-mcp`.
- Accesso: `pagina-accesso`, `accedi-keycloak`, `modo-accesso`, `campo-utente`, `campo-password`, `accedi`, `campo-codice`, `verifica-codice`.
- Patrimonio: `strumenti-mappa`, `mappa`, `modo-mappa`, `scelta-ambito`, `menu-ambito`, `scelta-nomi`, `scelta-codici`, `pannello-livelli`, `riquadro-sede`, `mappa-identifica`, `sede-da-correggere`, `carica-particelle`, `pannello-identifica`, `anteprima-conferma`, `dialogo-anteprima`, `conferma-identifica`, `barra-sessione-visure`, `canale-visure`, `apri-accesso`, `schermata-remota`, `elenco-sedi-visure`, `documenti-visure`, `avvia-scarico`.
- Nuovi affidamenti: `elenco-affidamenti`, `nuovo-affidamento`, `scheda-affidamento`, `sez-prestazione`, `sez-oggetto`, `sez-date`, `sez-sicurezza`, `sez-importi`, `sez-preventivi`, `sez-operatore`, `scelta-categoria`, `scelta-posa`, `scelta-natura`, `campo-dl`, `campo-cse`, `menu-persone`, `scelta-soa`, `dialogo-soa`, `controllo-importi`, `dialogo-da-completare`, `salva-affidamento`, `invia-affidamento`, `sez-attivazione`, `titolo-affidamento`, `titoli-simili`, `conferma-titolo`, `campo-cpv`, `scegli-cpv`, `cpv-secondari`, `aggiungi-cpv-secondario`, `campo-ccnl`, `crea-contratto`, `dialogo-cpv`, `cpv-evidenziato`, `cpv-non-selezionabile`, `dialogo-ccnl`, `ccnl-non-applicabile`, `destinatari-email`, `dialogo-destinatari`, `riquadro-ccnl`, `riquadro-cpv`, `controlla-cpv`.
- BIM, tavole e coordinamento: `genera-modelli`, `stampa-tutte`, `emetti-revisione`, `griglia-tavole`, `carta-scala`, `carta-stampa`, `foglio-carta`, `filtri-stampe`, `stampa-massiva`, `dialogo-stampa`, `matrice`, `casella-matrice`, `controlla-tutto`, `approva`, `scelta-bacheca`, `bacheca`, `nuovo-rilievo`, `apri-rilievo`, `regole-lente`.
- BIM: `barra-sede`, `barra-modelli`, `segnala`, `barra-vista`, `gruppo-<classi\|viste\|lenti\|tavole>`, `vista-<classi\|sezioni\|…>`, `modello-3d`, `pannello-vista`, `proprieta-elemento`, `solo-con-modelli`, `nuovo-modello`, `apri-insieme`, `dialogo-modello`, `esplora-esporta`, `riquadro-verifiche`, `esito-scelto`, `crea-segnalazione`, `elenco-segnalazioni`, `apri-nel-modello`, `pagina-oggi`, `legenda-coppia`, `acdat-nuovo`, `acdat-collega`, `acdat-matrice`, `acdat-invia-modelli`, `acdat-conferma`, `acdat-conflitto`, `controlla-ora`.
- Contratti: `filtro-categoria`, `filtro-anno`, `filtro-fase`, `menu-fase`, `filtro-operatore`, `crea-atto`, `campo-fase`, `campo-rup`, `riepilogo-ordini`, `nuovo-ordine`.
- Atti: `cerca-atti`, `filtro-contratto`, `elenco-atti`, `nuovo-atto` (pulsante), `dialogo-nuovo-atto`, `tipo-atto`, `scelta-contratto`, `scelta-fase`, `scelta-modello`, `crea`, `barra-editor`, `pannello-compila`, `pannello-atto`, `comandi-atto`, `verifica-checklist`, `scarica-atto`, `foglio-atto`, `campo-operatore`, `fasi`.
- Assistente: `chat`, `opzioni-assistente`, `argomenti-assistente`, `argomento-generale`, `argomento-<codice>` (`ambiente`, `edilizia`, `lavori_pubblici`, `antincendio`, `energia`, `sicurezza`, `impianti`, `sanita`), `regione-assistente`, `integra-rag`, `integra-internet`, `domanda`, `risposta`, `citazione`, `fonti-usate`, `campo-messaggio`, `invia`, `pannello-documenti`, `carica-documenti`, `dialogo-citazione`.
- Manutenzione ed Energia: `elenco-edifici`, `edificio-<codice>`, `mappa-edifici`.
- Archivi: `scheda-server-mcp`, `interno-esterno`, `attivo-mcp`, `prova-mcp`, `elenco-argomenti`, `argomento-<codice>`.
- Trasparenza: `dialogo-art35`.
- Amministrazione: `sezione-territorio`, `campo-cf-ente`, `campo-territorio`, `riquadro-mappa`, `sezione-gruppi`, `legenda-permessi`, `pennello-<usa|mostra|inattivo>`, `matrice-permessi`, `riga-<voce>`, `riga-<voce>-<scheda>`, `menu-permesso`, `modi-accesso`, `sezione-keycloak`, `prova-keycloak`, `sezione-ad`, `prova-ad`, `riepilogo-servizi`, `modalita-uscite`.

Ogni elemento con un suggerimento ha `data-tip`: con l'azione `hover` della scena il suggerimento
compare dopo 0,2 s (lo script aspetta 450 ms).

## Scene e screenshot

Formato delle scene e comandi: vedi l'intestazione di `../screenshot.py`. In breve:

```json
[{"id": "contratto-ordini", "pagina": "manuale",
  "url": "contratti/contratti/contratti_applicativi?stato=scheda&riga=AQ03CA04&tab=ordini",
  "viewport": {"w": 1440, "h": 900},
  "azioni": [{"hover": "ui:scheda-ordini"}],
  "evidenzia": ["ui:nuovo-ordine", {"selettore": "ui:scheda-ordini", "forma": "cerchio", "margine": 6}],
  "ritaglio": {"selettore": "ui:riepilogo-ordini", "margine": 16},
  "scala": 2}]
```

```sh
python3 sito/_build/screenshot.py --file scene/manuale.json   # le scene di un file
python3 sito/_build/screenshot.py --id contratto-ordini        # una scena
python3 sito/_build/screenshot.py --cambiate                   # solo le scene (o il mockup) cambiati
python3 sito/_build/screenshot.py --elenco                     # elenco delle scene
```

Le immagini vanno in `sito/assets/img/<pagina>/<id>.webp` (WebP, qualità 82). `--cambiate` confronta
l'impronta di ogni scena e di tutti i file del mockup con `scene/.cache.json`: cambiando il mockup si
rifotografano tutte le scene.

## Limiti

- È una replica statica: i clic cambiano solo l'hash (voci, schede, `data-apri`, menu utente, Guida).
  Gli stati si scelgono con i parametri, non con l'uso.
- Le funzioni descritte dai documenti del progetto ma non ancora nel codice locale (Assistenti al RUP,
  argomento Sanità, server MCP SISEPS, Ordini di lavoro al posto degli interventi) sono disegnate
  nello stile delle altre pagine: quando il codice arriva, controllare etichette e colonne.
- Il pulsante della mappa porta il nome breve del territorio del Profilo dell'ente; nel mockup il nome non è impostato
  (campo vuoto in Amministrazione → Organizzazione → Profilo dell'ente → Territorio), quindi il pulsante si chiama «Territorio» come nel codice.
- Le pagine meno usate (Popola, Webhook, Performance, Verifiche ANAC) sono riprodotte nelle parti
  principali, non in ogni dettaglio.
