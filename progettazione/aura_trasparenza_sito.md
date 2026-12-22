# Trasparenza → Obblighi e Contratti pubblicati (22/12/2026)

Codice: `common/trasparenza_sito/`, `api/src/routers/trasparenza_sito.py`, `worker/src/trasparenza_sito.py`,
`frontend/src/lib/ui/trasparenza_sito/`. Migrazione 0134. Nessuna IA.

## Decisioni dell'utente (22/12/2026)
- Solo gli obblighi dell'ufficio tecnico (registro estendibile).
- Contratti: i dati si leggono dal vecchio sito, il formato di pubblicazione è quello del nuovo portale.
- Art. 41 (sanità) e canoni di locazione esclusi. I canoni arriveranno con un menu e un gruppo di utenti dedicati.

## Scelte
- Il controllo delle pagine lo fa il worker; l'API registra solo la richiesta (`richiesto_il`).
- «Non trovato sul sito» non è «inadempiente»: le righe del sito sono di tutto l'ente, i contratti di AURA dell'ufficio.
- Finché nessun elenco è stato letto l'app non mostra contratti «mancanti».
- 30 giorni dopo la fine del periodo: soglia di lavoro, non termine di legge.
- Gli indirizzi stanno nel database (`tr_obblighi.url`, `url_portale`), mai nel codice.

## Siti letti
- **Fabrik (Joomla)**: righe `tr#list_<L>_com_fabrik_<L>_row_<id>`, campi nella classe `<tabella>___<campo>`; pagine con
  `limit<L>=100&limitstart<L>=N`; oltre la fine la tabella è vuota.
- **JCityGov**: pagina `dettaglio-trasparenza?…current-page=<voce>` → `a[data-idmenuitem=<voce>][data-mainurl]` → lista
  `<mainurl>/<voce>`. La sessione ricorda l'ultima lista: mai due letture con gli stessi cookie insieme. Si legge solo la
  prima pagina (20 righe, le più recenti).

## Da fare
- Atti dovuti per fase nella scheda del contratto (Allegato 1 della delibera ANAC 264/2023, in revisione).
- Elenco annuale dei progetti CUP e tabella del patrimonio da AURA; controlli per gli artt. 30, 37 e 38.
- Fascicolo per l'attestazione OIV; importazione dei procedimenti pubblicati; mockup e schermate del sito di documentazione.
