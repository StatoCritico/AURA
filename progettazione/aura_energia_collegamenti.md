# Energia → Collegamenti (Elyx, Ento) e server MCP dell'energia

Migrazione 0148. Codice: `common/energia/cliente.py`, `collegamenti.py`, `letture.py`, `fonti.py`, `strumenti.py`; `api/src/routers/energia_collegamenti.py`;
`frontend/src/lib/ui/energia/collegamenti.dart` e `collegamenti_letture.dart`; servizio `mcp-energia/`.

## Stato: predisposto, nessun dato si legge ancora dalle fonti

Le API di Elyx e di Ento non sono state consegnate all'ente. Ricerca della documentazione pubblica (23/12/2026):

| Fonte | Trovato | Non trovato |
| --- | --- | --- |
| Ento | Un server MCP in accesso anticipato, con ingresso tramite l'utenza Ento: <https://www.ento.ai/product/mcp>. Integrazioni in entrata via API, SFTP, Excel e CSV: <https://www.ento.ai/resources/data-integrations>. Caricamento di dati manuali in CSV: <https://learn.ento.ai/en/articles/1753930398-upload-of-manual-data> | Indirizzo del server MCP, tipo di autenticazione, elenco degli strumenti, documentazione di un'API per leggere i dati |
| Elyx (Bisy, gruppo Zucchetti) | Presentazione del prodotto, con integrazioni già fatte presso altri clienti: <https://digital360awards.dev1.digital360.it/wp-content/uploads/2023/02/DIGITAL-360-AWARDS-2021-BISY.pdf> | Qualunque specifica di API o servizio web. Il sito del prodotto (www.elyx.energy) non era leggibile al momento della ricerca |

Che Elyx e «ZEnergy Utility» siano oggi lo stesso prodotto è **DA VERIFICARE** con il fornitore.

Perciò `ClienteElyx` e `ClienteEnto` rispondono «API non ancora configurate» a ogni lettura. Nel codice non c'è alcun
indirizzo, parametro o formato presunto.

## Quando arrivano le specifiche

1. Scrivere i metodi del cliente (`siti`, `punti`, `consumi_mensili`, `curve`, `impianti`, `produzione`) in `common/energia/cliente.py`, usando
   `crea_http` e il segreto decifrato, e mettere `DOCUMENTATO = True`.
2. La sincronizzazione, le letture, le rotte e la pagina funzionano senza modifiche (provate con un cliente finto).
3. Da decidere allora: letture a orario nel worker. Oggi partono dalla pagina e durano quanto la richiesta: con molti POD e
   mesi conviene chiedere periodi brevi.

## Letture

`POST /energia/collegamenti/{fonte}/leggi` `{"cosa","conferma",…}`: anteprima, poi salvataggio. Serve «Usa» anche su Contatori
(consumi) o su Curve di carico (curve, produzione).

| `cosa` | Dati della fonte | Dove si salvano |
| --- | --- | --- |
| `consumi` (`anni`) | `ConsumoMensile`: kWh, Smc, m³ o MWh (convertiti); altre unità scartate con un avviso | `energia_consumi`, una serie per fonte |
| `curve` (`dal`, `al`, `grandezze`, `codici`) | `ValoreCurva`: energia di 15 minuti in kWh, con il fuso orario | archivio delle curve del POD |
| `produzione` (`dal`, `al`, `impianti`) | `Impianto` e `ValoreCurva` | archivio delle curve, punto `IMP<id>` |

L'impianto della fonte si riconosce dall'abbinamento salvato (`energia_codici_impianto`, sottoscheda «Codici degli impianti»), dal
codice GAUDÌ o CENSIMP, dal POD se da entrambe le parti c'è un solo impianto; altrimenti lo sceglie l'utente e AURA lo ricorda.

## Fonte che prevale

Risposta dell'ufficio (23/12/2026): curve da Ento, bollette e consumi da Elyx; l'amministratore può cambiarlo. Sottoscheda
«Impostazioni», due elenchi ordinati, tabella `energia_fonti_ordine`; la modifica è riservata al ruolo ADMIN e resta nel registro.

- Curve: Ento, e-distribuzione, Portale Consumi, Elyx, file. Regola in `aura_energia_curve.md`.
- Consumi, bollette e contatori: Elyx, distributore, Ento, foglio. Tutte le serie restano; nei volumi e in `mcp-energia` conta
  prima l'anno più recente completo, poi la fonte. Le serie di fonti diverse non si mescolano mese per mese.
- Contatori: se l'ha sincronizzato una fonte che prevale, l'altra compila solo i campi vuoti e il proprio riferimento; le
  differenze si segnalano.

## Sicurezza

- Segreti cifrati con `CHIAVE_CIFRATURA`; l'API dice solo «impostato». Il registro delle operazioni riporta i campi
  cambiati, mai i valori.
- `energia_collegamenti` non è nella griglia generica: se cambia il sito dell'indirizzo, il segreto salvato si toglie e va
  riscritto, così non può essere spedito altrove.
- Solo https verso siti pubblici, con controllo dell'IP contattato; reindirizzamenti non seguiti. Un gestionale nella rete
  interna si ammette con `ENERGIA_HOST_INTERNI` (nomi esatti), che imposta l'amministratore dell'installazione.
- La prova non spedisce chiavi o password a un'API non documentata: dice solo se il sito risponde (esito «parziale»). Fanno
  eccezione i due protocolli standard: token OAuth 2.0 (RFC 6749) e stretta di mano MCP.

## Sincronizzazione

Solo in lettura dalla fonte. «Confronta» mostra le differenze; si salvano le righe spuntate, purché identiche a quelle viste.

- Sito → sede: abbinamento già noto (`energia_codici_sede`), altrimenti codice della sede, altrimenti sceglie l'utente. Elyx ed
  Ento conservano il codice di AURA: se corrisponde a una sola sede valida il sito si abbina da solo, senza spunta, e si salva con
  la conferma. Non contano maiuscole, spazi, zeri iniziali né il nome dopo il codice («1ABC - nome»); un codice in mezzo al testo
  non vale. Se il codice contraddice un abbinamento già salvato si segnala, non si cambia.
- Punto → contatore: per ID della fonte, poi per vettore e codice.
- Un valore vuoto nella fonte non cancella quello di AURA. Un punto sparito si segnala. Un contatore eliminato in AURA non si
  riapre. I casi ambigui (due contatori, riferimento ripetuto) sono errori da risolvere a mano.
- Per salvare i contatori serve «Usa» anche su Energia → Contatori.

## mcp-energia

`docker compose --profile mcp up -d mcp-energia`, poi attivare «Energia» in Archivi → Server MCP. Strumenti: `cerca_sedi`,
`scheda_energetica`, `impianti`, `consumi`, `copertura_certificazioni`, `comunita_energetiche`, `pratiche_gse`.

- Colonne elencate una per una in `strumenti.py` (`COLONNE`): niente nominativi, codici fiscali, note né percorsi. I clienti
  nascosti sono dati di terzi e non escono. Nella scheda della sede si tolgono i campi con etichette personali; i messaggi
  delle sezioni passano invariati: le altre aree non ci devono scrivere nomi.
- I POD delle CER senza una sede dell'ente si contano ma non si elencano: possono essere di altri membri, anche persone fisiche.
- Copertura di APE e diagnosi: regole dell'area edifici (`edifici.copertura`), non ripetute qui: superficie interna o, se manca,
  lorda (`superficie_tipo`); la diagnosi non scade, `oltre_10_anni` è una segnalazione. Contributo ARERA: non calcolato.
- Una tabella che manca dà un messaggio, non un errore.
- Consumi: per ogni contatore e anno una fonte sola (la più completa; a parità, quella che prevale), per non contare due volte lo stesso consumo.
- **Deciso dall'ufficio (23/12/2026)**: chi usa l'assistente legge questi dati anche senza permessi sulla voce Energia, come per
  gli altri server MCP interni. La voce si attiva a mano, dopo l'avvio del servizio.
