# Codice di EuGEnio nella mappa di AURA

File copiati **senza modifiche** dal sito di EuGEnio (`fase5-sito/sito`, versione del 10/12/2026,
https://github.com/statocritico/eugenio) – EuGEnio © 2026 Paolo Bianco – Stato Critico – AGPL-3.0, stesso
autore di AURA:

| File | Cosa fa nella mappa di AURA |
|---|---|
| `vista3d.js` | vista three.js dentro MapLibre: muri, tetti a falde veri, volumi tecnici, finestre ipotetiche (1/8 della superficie in pianta per piano), ombre e luci di notte (`window.EUGENIO_VISTA3D`) |
| `edifici_calcoli.js` | calcoli degli edifici senza DOM: proiezione locale, falde stimate dal colmo, tetto ipotizzato, piani stimati dalla gronda, posizione del sole (`window.EUGENIO_EDIFICI`) |

Li collega `../aura_modello.js` (vista «Modello», 18/12/2026). Per aggiornarli si ricopiano dal sito di EuGEnio e si
prova la vista Modello: `aura_modello.js` usa di `vista3d.js` solo `collega`, `aggiorna`, `verifica`, `nascosti`,
`impostaSole` e `info`, e di `edifici_calcoli.js` `proiezione`, `chiudi`, `area`, `faldeStimate`, `tettoIpotizzato`, `tettoScelto`, `rettangoloTetto`,
`pianiCorpo` (tramite `vista3d.js`) e `sole`.
