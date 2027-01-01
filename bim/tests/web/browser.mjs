// Chrome senza finestra con WebGL software, per le prove del visualizzatore.
import puppeteer from 'puppeteer-core';

export async function apriBrowser() {
  return puppeteer.launch({
    executablePath: process.env.CHROME ?? '/usr/bin/google-chrome', headless: true,
    args: ['--no-sandbox', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--no-proxy-server'],
    protocolTimeout: 300_000,
  });
}

/** Pagina ospite con il visualizzatore dentro; raccoglie errori, violazioni della CSP e richieste fuori dal server. */
export async function apriPagina(browser, porta, { larga = 1360, alta = 820 } = {}) {
  const pagina = await browser.newPage();
  await pagina.setViewport({ width: larga, height: alta });
  const errori = [];
  const esterne = [];
  pagina.on('console', (m) => { if (['error', 'warn'].includes(m.type())) errori.push(`${m.type()}: ${m.text()}`); });
  pagina.on('pageerror', (e) => errori.push(`eccezione: ${e.stack ?? e.message}`));
  pagina.on('request', (r) => { if (!/^(http:\/\/localhost:|blob:|data:)/.test(r.url())) esterne.push(r.url()); });
  pagina.on('requestfailed', (r) => errori.push(`richiesta non riuscita: ${r.url()} ${r.failure()?.errorText}`));
  await pagina.goto(`http://localhost:${porta}/`);
  await pagina.waitForFunction(() => window.messaggi?.some((m) => m.tipo === 'pronto' || m.tipo === 'errore'), { timeout: 60_000 });
  const cornice = pagina.frames().find((f) => f.url().includes('/bim3d/'));
  const manda = (m) => pagina.evaluate((x) => window.manda(x), m);
  const attendi = async (tipo, ms = 120_000) => {
    await pagina.waitForFunction((t) => window.messaggi.some((m) => m.tipo === t), { timeout: ms, polling: 100 }, tipo);
    return pagina.evaluate((t) => {
      const i = window.messaggi.findLastIndex((m) => m.tipo === t);
      const m = window.messaggi[i];
      window.messaggi = window.messaggi.filter((x) => x.tipo !== t);
      return m;
    }, tipo);
  };
  const dimentica = (tipo) => pagina.evaluate((t) => { window.messaggi = window.messaggi.filter((m) => m.tipo !== t); }, tipo);
  return { pagina, cornice, manda, attendi, dimentica, errori, esterne };
}
export const pausa = (ms) => new Promise((r) => { setTimeout(r, ms); });

/** Le voci stanno in gruppi: apre il gruppo di [voce] (id o testo della linguetta) se la linguetta non si vede ancora. */
const DI_GRUPPO = { Classi: 'classi', Struttura: 'struttura', Esplora: 'esplora', Modelli: 'modelli', Viste: 'viste', Sezioni: 'sezioni', Lenti: 'lenti', Colora: 'colora',
  Contesto: 'dintorni', 'Piante e DXF': 'tavole', 'Spazio carta': 'carta', Misure: 'misure', Rilievi: 'nuvole', 'DXF sotto il modello': 'piante', Verifica: 'verifica', Guide: 'guide' };
export async function apriVoce(cornice, nome) {
  const voce = DI_GRUPPO[nome] ?? nome;
  const stato = await cornice.evaluate((v) => {
    const l = document.querySelector(`.schede.gruppo [data-voce="${v}"]`);
    if (l?.offsetParent) { l.click(); return 'fatto'; }
    const g = document.querySelector(`.voce-barra[data-voci~="${v}"]`);
    if (!g) return 'manca';
    const aperto = g.getAttribute('aria-pressed') === 'true';
    if (!aperto) g.click();
    return g.dataset.voci.includes(' ') ? 'gruppo' : aperto ? 'aperto' : 'fatto';
  }, voce);
  if (stato === 'gruppo') {
    const e = await cornice.waitForSelector(`.schede.gruppo [data-voce="${voce}"]`);
    if (await e.evaluate((x) => x.getAttribute('aria-selected') === 'true')) return true; // il gruppo l'ha già aperta
    // una guida aperta si sposta dalla linguetta entro mezzo secondo: si clicca quando è libera, come fa una persona
    await cornice.waitForFunction((x) => {
      const r = x.getBoundingClientRect();
      return x.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
    }, { timeout: 5000 }, e);
    await e.click();
  }
  return stato !== 'manca';
}
export const eVoce = (nome) => Object.hasOwn(DI_GRUPPO, nome);
