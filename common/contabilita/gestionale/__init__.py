"""AURA – Contabilità: collegamento al gestionale contabile dell'ente (23/12/2026,
progettazione/aura_contabilita.md).

I riferimenti del web service (WSDL, credenziali, nomi delle operazioni) NON sono ancora disponibili: qui non c'è nessuna
operazione data per vera. `wsdl` descrive il servizio dal suo WSDL, `soap` parla con il servizio, `mappatura` dice come le
funzioni neutre di AURA diventano operazioni e campi (la scrive l'amministratore), `adattatore` dà un'unica
interfaccia al web service e alla cartella dei file, `collegamento` tiene la configurazione, `sincronizza` confronta e registra le fatture. Tutto in
sola lettura verso il gestionale: le liquidazioni si registrano lì a mano.
"""
