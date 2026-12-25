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
