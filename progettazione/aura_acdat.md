# AURA – collegamento a un ACDat esterno (24/12/2026)

Richiesta dell'utente (24/12, 09:47): svilupparlo subito, sullo standard, con verifiche all'avvio, perché AURA può essere usata da
enti diversi con ACDat diversi. Migrazione riservata **0213**. Ramo `bim/acdat`.

- **Standard**: OpenCDE di buildingSMART (Foundation API, Documents API, BCF API 2.1/3.0). Nessuna dipendenza da un prodotto.
- **Verifiche delle capacità** a ogni avvio, al salvataggio della configurazione e a richiesta: che cosa il servizio offre
  davvero (versioni, autenticazione, documenti in lettura e invio, segnalazioni, commenti, viste, permessi). AURA mostra e usa solo
  ciò che è stato verificato; il resto è disattivato con il motivo. Un ACDat spento non ferma AURA né gli altri collegamenti.
- **Più collegamenti per ente** (l'ACDat dell'ente, quello della Regione, quello di un progettista).
- **Verso l'esterno va solo ciò che una persona sceglie**: anteprima di che cosa parte e verso dove, conferma, registro delle uscite.
  Nessun automatismo da CONTRATTI. Dall'ACDat ad AURA l'allineamento può essere periodico.
- **Server MCP `mcp-acdat`**: sola lettura per l'assistente. I trasferimenti li fa il connettore, non MCP.
- Gli esterni entrano solo nell'ACDat, mai in AURA. L'ACDat è un componente esterno non modificato.
- Prova reale con SiteKeep Community 1.0.1 (AGPL-3.0) e con un secondo servizio finto che offre meno funzioni.

## Come è fatto (24/12/2026)

- Codice: `common/acdat/` (rete, cliente, accesso, capacità, segnalazioni, documenti, strumenti MCP), `api/src/routers/acdat.py`, `worker/src/acdat.py`,
  `mcp-acdat/`, `frontend/src/lib/ui/bim/acdat*.dart`, tabelle nella 0213.
- **Account**: con OAuth2 ognuno collega il proprio. Le letture di chi non l'ha fatto, e i lavori automatici, usano quello scelto
  dall'amministratore; le scritture, la scelta e l'invio dei documenti mai (le pagine dell'ACDat vogliono la stessa persona).
- **Un solo indirizzo di ritorno**, `/api/v1/bim/acdat/ritorno`, per l'accesso e per i documenti: alcuni ACDat (SiteKeep) accettano solo
  indirizzi registrati, uguali lettera per lettera. Chi torna si riconosce da un cookie Lax legato all'operazione.
- **Capacità**: `si`, `no`, `non_verificabile`; `usabile` dice se il codice può provarci. Quelle che scrivono diventano «si» solo dopo un uso
  riuscito di una persona (`acdat_collegamenti.prove`). Un servizio spento o un accesso scaduto non cancellano la matrice.
- **Conflitti**: confronto a tre fra AURA, ACDat e l'ultimo allineamento (`acdat_segnalazioni.base`).
- **Limiti dello standard**: la Documents API non ha elenco né ricerca, i documenti si scelgono nelle pagine dell'ACDat; la BCF API non dice lo
  stato di pubblicazione. Il client credentials non è previsto da OpenCDE: è ammesso solo dove il servizio lo accetta.
- **Non ancora**: file diversi dagli IFC in uscita, corrispondenza fra i vocabolari di AURA e del progetto BCF (l'anteprima avvisa), registrazione
  automatica del client.
- **Prova reale**: SiteKeep Community 1.0.1. Offre Foundation 1.1 e Documents 1.0; la BCF API non c'è ancora, quindi le segnalazioni sono
  provate solo con il servizio finto (`common/tests/acdat_finto.py`).
