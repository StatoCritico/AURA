// L'app compilata in un Chrome vero: Flutter disegna su un canvas, quindi si trovano i comandi nell'albero di accessibilità e si clicca
// con il mouse nel loro centro (così un comando coperto o fuori dallo schermo non si riesce a usare, come per una persona).
import puppeteer from 'puppeteer-core';

export const pausa = (ms) => new Promise((r) => { setTimeout(r, ms); });
export const PASSWORD = process.env.PROVA_PASSWORD ?? 'Password-di-prova-1';
const RADICE = process.env.PROVA_URL ?? 'http://localhost:8500';

export function apriChrome(altre = []) {
  return puppeteer.launch({
    executablePath: process.env.CHROME ?? '/usr/bin/google-chrome', headless: true, protocolTimeout: 600_000,
    args: ['--no-sandbox', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--no-proxy-server', ...altre],
  });
}

/** Una persona: contesto proprio (cookie), pagina aperta, accesso fatto. */
export async function entra(browser, utente, { larga = 1440, alta = 900, scuro = false, scarica = null, dove = '/' } = {}) {
  const contesto = await browser.createBrowserContext();
  const pagina = await contesto.newPage();
  await pagina.setViewport({ width: larga, height: alta, isMobile: larga < 600, hasTouch: larga < 600 });
  if (scuro) await pagina.emulateMediaFeatures([{ name: 'prefers-color-scheme', value: 'dark' }]);
  const errori = [];
  pagina.on('console', (m) => { if (['error', 'warn'].includes(m.type())) errori.push(`${m.type()}: ${m.text()}`); });
  pagina.on('pageerror', (e) => errori.push(`eccezione: ${e.message}`));
  pagina.on('response', (r) => { if (r.status() >= 400) errori.push(`${r.status()} ${r.request().method()} ${r.url().replace(RADICE, '')}`); });
  if (scarica) {
    const cdp = await browser.target().createCDPSession();
    await cdp.send('Browser.setDownloadBehavior', { behavior: 'allow', downloadPath: scarica, browserContextId: contesto.id });
  }
  const r = await contestoAccesso(pagina, utente);
  if (r !== 200) throw new Error(`Accesso di ${utente}: ${r}`);
  await pagina.goto(RADICE + dove);
  const p = { pagina, contesto, errori, ...comandi(pagina) };
  await p.accessibile();
  return p;
}

async function contestoAccesso(pagina, utente) {
  await pagina.goto(`${RADICE}/config.json`);
  return pagina.evaluate(async (username, password) => (await fetch('/api/v1/auth/login', { method: 'POST',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username, password }) })).status, utente, PASSWORD);
}

function comandi(pagina) {
  /** I nodi visibili dell'albero di accessibilità: testo, ruolo, centro. */
  const nodi = () => pagina.evaluate(() => {
    const radice = document.querySelector('flt-semantics-host') ?? document.querySelector('flutter-view');
    if (!radice) return [];
    return [...radice.querySelectorAll('flt-semantics, input, textarea')].map((e) => {
      const r = e.getBoundingClientRect();
      const proprio = [...e.childNodes].filter((n) => n.nodeType === 3 || n.nodeName === 'SPAN').map((n) => n.textContent).join(' ');
      return { testo: (e.getAttribute('aria-label') || proprio || e.value || '').trim(), ruolo: e.getAttribute('role') ?? e.tagName.toLowerCase(),
        x: r.x + r.width / 2, y: r.y + r.height / 2, l: Math.round(r.width), a: Math.round(r.height), spento: e.getAttribute('aria-disabled') === 'true',
        scelto: e.getAttribute('aria-checked') ?? e.getAttribute('aria-selected') };
    }).filter((n) => (n.testo || /input|textarea|textbox/.test(n.ruolo)) && n.l > 0 && n.a > 0);
  });
  const trova = async (testo, { n = 0, ruolo = null, attesa = 15_000 } = {}) => {
    const fine = Date.now() + attesa;
    const vale = (x) => (testo instanceof RegExp ? testo.test(x.testo) : x.testo === testo || x.testo.split('\n').includes(testo)) && (!ruolo || x.ruolo === ruolo);
    for (;;) {
      const t = (await nodi()).filter(vale);
      if (t.length > n) return t[n];
      if (Date.now() > fine) throw new Error(`Non trovo «${testo}»`);
      await pausa(200);
    }
  };
  const premi = async (testo, opzioni) => {
    let x = await trova(testo, opzioni);
    await pausa(150); // le finestre arrivano con un'animazione
    x = await trova(testo, opzioni);
    if (x.spento) throw new Error(`«${testo}» è spento`);
    await pagina.mouse.click(x.x, x.y);
    await pausa(opzioni?.dopo ?? 500);
    return x;
  };
  return {
    nodi, trova, premi,
    accessibile: async () => {
      await pagina.waitForSelector('flt-semantics-placeholder, flt-semantics-host flt-semantics', { timeout: 90_000 });
      await pagina.evaluate(() => document.querySelector('flt-semantics-placeholder')?.click());
      await pausa(1500);
    },
    scrivi: async (testo, valore, opzioni) => {
      await premi(testo, opzioni);
      await pagina.keyboard.down('Control'); await pagina.keyboard.press('a'); await pagina.keyboard.up('Control');
      await pagina.keyboard.type(valore, { delay: 5 });
      await pausa(300);
    },
    testi: async () => (await nodi()).map((n) => `${n.ruolo}${n.spento ? '(spento)' : ''} ${JSON.stringify(n.testo)} @${Math.round(n.x)},${Math.round(n.y)} ${n.l}x${n.a}`).join('\n'),
    foto: (file) => pagina.screenshot({ path: file }),
    file: async (azione, ...file) => { const [f] = await Promise.all([pagina.waitForFileChooser({ timeout: 15_000 }), azione()]); await f.accept(file); },
    /** Il visualizzatore dentro l'app: l'iframe visibile. */
    cornice: async (attesa = 60_000) => {
      const fine = Date.now() + attesa;
      for (;;) {
        for (const f of pagina.frames().filter((x) => x.url().includes('/bim3d/')).reverse()) {
          const e = await f.frameElement().catch(() => null);
          const b = await e?.boundingBox();
          if (b && b.width > 50 && b.height > 50) return f;
        }
        if (Date.now() > fine) throw new Error('Il visualizzatore non si è aperto');
        await pausa(300);
      }
    },
  };
}
