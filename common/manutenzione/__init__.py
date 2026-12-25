"""Manutenzione: autorizzazioni, verifiche e registri degli impianti (23/12/2026, progettazione/aura_manutenzione.md).

Un solo motore (`base.py`): ogni registro è un modulo di questo pacchetto che espone `TABELLE`, una lista di
`base.Tabella`; `registri.py` li raccoglie e la griglia di Patrimonio (/api/v1/patrimonio/<tabella>) li mostra, li
modifica, li esporta e li importa da Excel senza altro codice. Gli impianti restano censiti nel gestionale tecnico
dell'ente: qui solo ciò che serve alle autorizzazioni, con il codice dell'impianto nel gestionale."""
