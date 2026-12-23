# portali-energia – accesso assistito ai portali dell'energia

Servizio gemello di `visure-sister` (moduli generici ripresi da lì, a loro volta derivati da
[visura-api](https://github.com/zornade/visura-api) di zornade, AGPL-3.0-only; il sorgente modificato è in questo
repository). L'utente entra da sé nel portale guardando in AURA il browser del server; poi il servizio scarica le curve
quartorarie. Contratto e scelte: `progettazione/aura_energia_curve.md`.

- **Mai credenziali**: password, codici e CAPTCHA li inserisce l'utente nella pagina; il corpo di `/input` non va nei log.
- **Solo i pulsanti della pagina**, mai le API interne dei portali. Il browser si presenta come Chromium senza finestra:
  se il portale lo rifiuta, i CSV si caricano a mano in AURA.
- **CAPTCHA o sessione scaduta**: il lavoro va `in_pausa`, la sessione in `attesa`; quando la pagina torna pronta il
  lavoro riprende dal primo mese non ancora scaricato.
- **Canali**: `e_distribuzione` (scarico automatico della curva di attiva prelevata), `acquirente_unico` (solo accesso:
  il servizio raccoglie i file che l'utente scarica dalla pagina).
- Selettori e testi in `src/portale.py`; «DA VERIFICARE» = mai visto dal vero.

| variabile | predefinito | |
|---|---|---|
| `API_KEY` | – | obbligatoria (almeno 16 caratteri), intestazione `X-API-Key` |
| `SESSIONI_MASSIME` | 3 | sessioni contemporanee |
| `INATTIVITA_MINUTI` | 30 | poi la sessione si chiude |
| `CONSERVA_ORE` | 24 | durata dei file temporanei |
| `LOG_LEVEL`, `DATI_DIR`, `CHROMIUM_PATH` | INFO, /dati, – | |

Prove (Chromium vero contro un portale finto locale, mai i siti veri):

```bash
cd portali-energia && pip install -r requirements-test.txt && python -m playwright install chromium && python -m pytest -q
```
