"""Macro e procedure guidate di AURA (progettazione/aura_macro.md): il linguaggio dei file `.aura`.

`lessico` → `espressioni` e `sintassi` (albero) → `compila` (istruzioni piatte con contatore) → `interprete`. Le operazioni sono le
rotte dell'API: `catalogo` ne tiene l'elenco, `sicurezza` dice quali si eseguono, quali si confermano, quali si fanno solo a mano.
Qui niente Flask e niente database: chi esegue (api/src/macro_esecuzione.py) passa un «ponte» all'interprete.
Controllo di un file: `python3 -m common.macro.controlla file.aura`."""
