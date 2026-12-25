// Ctrl+rotella ingrandisce e rimpicciolisce la pagina come in ogni sito (richiesta dell'utente, 25/12/2026).
// Flutter prende la rotella con Ctrl come gesto di scala e annulla lo zoom del browser: qui l'evento si ferma prima che
// gli arrivi, senza annullarlo, e lo zoom lo fa il browser (percentuale, Ctrl+0, ricordo per sito compresi).
// La rotella da sola continua a scorrere. Dentro le mappe e gli altri riquadri incorporati decide il riquadro.
window.addEventListener('wheel', function (e) {
  if (e.ctrlKey) e.stopImmediatePropagation();
}, { capture: true, passive: true });
