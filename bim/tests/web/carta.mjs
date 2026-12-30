// Prove dello spazio carta in Chrome: finestre, misure in millimetri, strumenti, salvataggio, conflitto, permessi, telefono.
//
//   npx vite build && node tests/web/carta.mjs [cartella degli screenshot]        (SOLO=<testo> per una prova)
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { apriBrowser, apriPagina, pausa } from './browser.mjs';
import { avvia } from './server_finto.mjs';

const foto = process.argv[2] ? path.resolve(process.argv[2]) : null;
if (foto) fs.mkdirSync(foto, { recursive: true });
const solo = process.env.SOLO ? new RegExp(process.env.SOLO) : null;
const S = await avvia(0);
const [V1, , IMP] = S.versioni;
const browser = await apriBrowser();
let riuscite = 0;
const fallite = [];

async function prova(nome, f, opzioni) {
  if (solo && !solo.test(nome)) return;
  const p = await apriPagina(browser, S.porta, opzioni);
  const { cornice, pagina } = p;
  Object.assign(p, {
    scatta: async (n) => { if (foto) await pagina.screenshot({ path: path.join(foto, `carta_${n}.png`) }); },
    premi: async (testo, dove = 'body') => {
      const b = await cornice.waitForFunction((t, d) => [...document.querySelectorAll(`${d} button, ${d} summary`)].filter((x) => x.offsetParent && !x.disabled)
        .find((x) => (x.innerText.trim() || x.getAttribute('aria-label')) === t || x.getAttribute('aria-label') === t), { timeout: 15_000 }, testo, dove);
      await b.evaluate((x) => x.click());
      await pausa(60);
    },
    campo: async (k, v) => {
      await cornice.$eval(`[data-k="${k}"]`, (e, x) => { e.focus(); e.value = x; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); }, v);
      await pausa(60);
    },
    apriSezione: (k) => cornice.$eval(`[data-k="sez-${k}"]`, (e) => { if (!e.parentElement.open) e.click(); }).then(() => pausa(80)),
    /** la tavola come sta nell'archivio, dopo il salvataggio */
    salvata: async () => {
      await cornice.waitForFunction(() => document.querySelector('.carta-stato')?.className.includes('salvata'), { timeout: 15_000 });
      return structuredClone(p.tavola ? S.stato.tavole.find((t) => t.id === p.tavola) : S.stato.tavole.at(-1));
    },
    /** dal millimetro del foglio al pixel della pagina, con la vista «tutto il foglio» */
    px: async (x, y) => cornice.evaluate(([mx, my, c]) => {
      const r = document.querySelector('.carta-tela').getBoundingClientRect();
      const k = Math.min((r.width - 44) / c.larga, (r.height - 44) / c.alta);
      return [r.x + 32 + (r.width - 44 - c.larga * k) / 2 + mx * k, r.y + 32 + (r.height - 44 - c.alta * k) / 2 + my * k];
    }, [x, y, (p.tavola ? S.stato.tavole.find((t) => t.id === p.tavola) : S.stato.tavole.at(-1)).foglio.carta]),
  });
  p.clic = async (x, y, o) => { await pagina.mouse.click(...(await p.px(x, y)), o); await pausa(80); };
  p.trascina = async (a, b) => {
    await pagina.mouse.move(...(await p.px(...a)));
    await pagina.mouse.down();
    await pagina.mouse.move(...(await p.px((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)), { steps: 3 });
    await pagina.mouse.move(...(await p.px(...b)), { steps: 3 });
    await pagina.mouse.up();
    await pausa(120);
  };
  p.tasto = async (...t) => {
    for (const x of t.slice(0, -1)) await pagina.keyboard.down(x);
    await pagina.keyboard.press(t.at(-1));
    for (const x of t.slice(0, -1).reverse()) await pagina.keyboard.up(x);
    await pausa(80);
  };
  /** aggiunge una finestra e aspetta che ci sia */
  p.aggiungi = async (cosa) => {
    const n = await cornice.$$eval('[data-k^="o-"]', (l) => l.length).catch(() => 0);
    if (cosa) await cornice.select('[data-k="nuova-cosa"]', cosa);
    await p.premi('Aggiungi');
    await cornice.waitForFunction((k) => document.querySelectorAll('[data-k^="o-"]').length > k, { timeout: 60_000, polling: 100 }, n);
    await pausa(100);
  };
  try {
    await f(p);
    const brutti = p.errori.filter((e) => !/GPU stall|GL_CLOSE_PATH|ERR_ABORTED|willReadFrequently/.test(e) && !p.attesi?.test(e));
    assert.deepEqual(brutti, [], 'errori in console');
    assert.deepEqual(p.esterne, [], 'richieste a siti esterni');
    riuscite++;
    console.log(`ok   ${nome}`);
  } catch (e) {
    fallite.push(nome);
    console.log(`NO   ${nome}\n${e.stack}\n${p.errori.join('\n')}`);
    await pagina.screenshot({ path: path.join(foto ?? '/tmp', `carta_errore_${fallite.length}.png`) }).catch(() => {});
  }
  await pagina.close();
}
/** Una tavola già in archivio. */
function tavola(finestre = [], altro = {}) {
  const t = { id: `t-${S.stato.tavole.length}`, serie_id: 'serie-1', numero: 'A-1', titolo: 'Prova', aggiornato_il: String(++S.stato.orologio),
    foglio: { formato: 1, carta: { nome: 'A3', larga: 420, alta: 297, margini: { sinistra: 20, destra: 10, alto: 10, basso: 10 } }, cartiglio: null, campi: {}, finestre, annotazioni: [], ...altro } };
  S.stato.tavole.push(t);
  return t;
}
const pianta = (altro = {}) => ({ id: 'f1', soggetto: { tipo: 'pianta', piano: 'Piano terra', quota: 0, taglio: 1.2, profondita: 1.25 }, versioni: [V1.id], x: 40, y: 30, larga: 140, alta: 100,
  scala: 100, ruota: 0, centro: null, titolo: '', mostra_titolo: true, cornice: true, bloccata: false, nascoste: false, classi_spente: [], lente: null, quote: [], ...altro });
const apri = async (p, t, altro = {}) => {
  p.tavola = t.id;
  await p.manda({ tipo: 'apri', versioni: [], modo: 'carta', tavola: t.id, permesso: 'usa', tema: 'chiaro', sede_id: 1, ...altro });
  await p.cornice.waitForSelector('.foglio.carta:not([hidden])', { timeout: 15_000 });
  await pausa(300);
};
/** aspetta che le finestre siano calcolate e disegnate */
const disegnata = async (p) => {
  await p.cornice.waitForSelector('.foglio.carta[aria-busy="false"]', { timeout: 60_000 });
  await p.cornice.evaluate(() => new Promise((f) => { requestAnimationFrame(() => requestAnimationFrame(f)); }));
  await pausa(300);
};

await prova('tavola nuova: pianta, prospetto, sezione, assonometria e dettaglio', async (p) => {
  await p.manda({ tipo: 'apri', versioni: [V1, IMP], modo: 'carta', permesso: 'usa', tema: 'chiaro', sede_id: 1 });
  await p.attendi('caricato');
  await p.premi('Nuova tavola');
  await p.cornice.waitForSelector('dialog input');
  await p.cornice.type('dialog input', 'Pianta e sezioni');
  await p.premi('Crea', 'dialog');
  await p.cornice.waitForSelector('[data-guida="carta-nuova-finestra"]');
  await p.apriSezione('oggetti');
  await p.aggiungi();
  let t = await p.salvata();
  p.tavola = t.id;
  assert.equal(t.foglio.finestre.length, 1);
  let z = t.foglio.finestre[0];
  assert.equal(z.soggetto.tipo, 'pianta');
  await p.scatta('1_pianta');
  await p.campo('scala', '100');
  await p.apriSezione('misure');
  await p.campo('larga', '134');
  await p.campo('alta', '96');
  z = (await p.salvata()).foglio.finestre[0];
  assert.deepEqual([z.scala, z.larga, z.alta], [100, 134, 96]);
  // sezione tracciata sulla pianta con due tocchi
  await p.premi('Sezione');
  const mezzo = z.y + z.alta / 2;
  await p.clic(z.x + 2, mezzo);
  await p.pagina.mouse.move(...(await p.px(z.x + 100, mezzo)));
  await pausa(100);
  await p.scatta('2_traccia');
  await p.clic(z.x + z.larga - 2, mezzo);
  await p.cornice.waitForFunction(() => document.querySelector('.carta-pannello .scheda-testa')?.innerText.includes('Sezione A-A'), { timeout: 60_000 });
  t = await p.salvata();
  const s = t.foglio.finestre[1];
  assert.equal(s.soggetto.nome, 'A-A');
  assert.ok(Math.abs(s.soggetto.da[1] - s.soggetto.a[1]) < 0.02 && s.soggetto.da[0] < s.soggetto.a[0], JSON.stringify(s.soggetto));
  assert.ok(Math.abs(s.soggetto.da[1] - 4) < 0.6, `a metà edificio: ${s.soggetto.da}`);
  assert.equal(t.foglio.annotazioni.length, 6);
  await p.aggiungi('l:fronte');
  await p.aggiungi('a:se');
  await p.premi('Dettaglio');
  await p.trascina([z.x + 8, z.y + 8], [z.x + 38, z.y + 30]);
  t = await p.salvata();
  const d = t.foglio.finestre.at(-1);
  assert.equal(d.titolo, 'Dettaglio 1');
  assert.ok(d.scala < 100, 'il dettaglio è ingrandito');
  await p.tasto('Escape');
  await p.scatta('3_tutte');
  // annulla fino al foglio vuoto e ripeti tutto
  const finale = JSON.stringify(t.foglio);
  for (let i = 0; i < 12; i++) await p.tasto('Control', 'z');
  assert.equal((await p.salvata()).foglio.finestre.length, 0);
  for (let i = 0; i < 12; i++) await p.tasto('Control', 'y');
  assert.equal(JSON.stringify((await p.salvata()).foglio), finale);
});

await prova('una misura nota è giusta in millimetri sul foglio, con i modelli chiusi', async (p) => {
  await apri(p, tavola([pianta()]));
  await disegnata(p);
  await p.premi('Anteprima di stampa');
  await pausa(800);
  // l'edificio di prova è largo 12 m e profondo 8 m: a 1:100 sono 120 × 80 mm, più mezza linea (0,2 mm) per parte
  const m = await p.cornice.evaluate((carta) => {
    const c = document.querySelector('.carta-tela canvas');
    const r = c.width / c.clientWidth;
    const k = Math.min((c.clientWidth - 24) / carta.larga, (c.clientHeight - 24) / carta.alta) * r;
    const ox = 12 * r + (c.width - 24 * r - carta.larga * k) / 2, oy = 12 * r + (c.height - 24 * r - carta.alta * k) / 2;
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    let [x0, y0, x1, y1] = [1e9, 1e9, -1e9, -1e9];
    // dentro la finestra, lontano dalla cornice
    for (let y = Math.round(oy + 33 * k); y < oy + 127 * k; y++) for (let x = Math.round(ox + 43 * k); x < ox + 177 * k; x++) {
      if (d[(y * c.width + x) * 4] > 170) continue;
      x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y);
    }
    return { larga: (x1 - x0 + 1) / k, alta: (y1 - y0 + 1) / k, sinistra: (x0 - ox) / k, pixel: 1 / k };
  }, S.stato.tavole.at(-1).foglio.carta);
  console.log('     misura in mm:', JSON.stringify(m));
  assert.ok(Math.abs(m.larga - 120.4) <= 1.5 * m.pixel, `larghezza ${m.larga}`);
  assert.ok(Math.abs(m.alta - 80.4) <= 1.5 * m.pixel, `profondità ${m.alta}`);
  assert.ok(Math.abs(m.sinistra - 49.8) <= 1.5 * m.pixel, 'centrata nel riquadro');
  await p.scatta('4_anteprima');
}, { larga: 1900, alta: 1000 });

await prova('strumenti, entrare nella finestra, tastiera, copia e incolla', async (p) => {
  await apri(p, tavola([pianta(), pianta({ id: 'f2', x: 220, y: 40, larga: 100, alta: 90, scala: 200, soggetto: { tipo: 'prospetto', lato: 'fronte' } })]));
  await disegnata(p);
  const f = async () => (await p.salvata()).foglio;
  // quota da uno spigolo all'altro del muro sud: si aggancia agli estremi. Pianta centrata: x = 110 ± 60, y = 80 ± 40
  await p.premi('Quota');
  await p.clic(50, 120);
  await p.clic(170, 120);
  await p.clic(110, 125);
  await p.tasto('Escape');
  const q = (await f()).finestre[0].quote;
  assert.equal(q.length, 1);
  assert.ok(Math.abs(Math.hypot(q[0].a[0] - q[0].b[0], q[0].a[1] - q[0].b[1]) - 12) < 1e-4, JSON.stringify(q));
  // annotazioni
  await p.premi('Testo');
  await p.clic(60, 170);
  await pausa(150);
  await p.campo('testo', 'Vedi relazione');
  await p.premi('Nuvola di revisione');
  await p.trascina([60, 40], [100, 70]);
  await p.premi('Freccia');
  await p.trascina([200, 180], [160, 130]);
  await p.premi('Freccia del nord');
  await p.clic(380, 40);
  await p.premi('Scala grafica');
  await p.clic(60, 185);
  const a = (await f()).annotazioni;
  assert.deepEqual(a.map((x) => x.tipo), ['testo', 'nuvola', 'freccia', 'nord', 'scala_grafica']);
  assert.equal(a[0].testo, 'Vedi relazione');
  // doppio clic: si entra e il disegno si sposta dentro
  await p.clic(270, 90, { count: 2 });
  assert.match(await p.cornice.$eval('.carta-aiuto', (e) => e.innerText), /Sei dentro la finestra/);
  await p.trascina([270, 90], [280, 90]);
  let z = (await f()).finestre[1];
  assert.equal(z.x, 220);
  assert.ok(Math.abs(z.centro[0] - (6 - 2)) < 0.06, `10 mm a 1:200 sono 2 m: ${z.centro}`);
  await p.scatta('5_dentro');
  await p.tasto('Escape');
  // tastiera: 1 mm, poi 10 con Maiusc
  await p.tasto('ArrowRight');
  await p.tasto('Shift', 'ArrowDown');
  z = (await f()).finestre[1];
  assert.deepEqual([z.x, z.y], [221, 50]);
  // trascinandola vicino al bordo alto dell'altra (y = 30) ci si allinea
  await p.trascina([270, 100], [270, 81]);
  assert.equal((await f()).finestre[1].y, 30);
  // copia, incolla, togli, annulla
  await p.tasto('Control', 'c');
  await p.tasto('Control', 'v');
  assert.equal((await f()).finestre.length, 3);
  await p.tasto('Delete');
  assert.equal((await f()).finestre.length, 2);
  await p.tasto('Control', 'z');
  assert.equal((await f()).finestre.length, 3);
  // e su un'altra tavola
  const altra = tavola();
  await p.manda({ tipo: 'apri', modo: 'carta', tavola: altra.id });
  p.tavola = altra.id;
  await pausa(600);
  await p.cornice.focus('.carta-tela canvas:last-child');
  await p.tasto('Control', 'v');
  assert.equal((await f()).finestre.length, 1);
});

await prova('classi, linee nascoste, formato, penne, cartiglio', async (p) => {
  await apri(p, tavola([pianta({ nascoste: true }), pianta({ id: 'f2', x: 200, scala: 200, ruota: 30 })]));
  await disegnata(p);
  await p.clic(110, 80);
  await p.apriSezione('classi');
  await p.scatta('6_proprieta');
  await p.cornice.waitForSelector('[data-k="classe-IFCWINDOW"]');
  await p.cornice.$eval('[data-k="classe-IFCWINDOW"]', (e) => e.click());
  assert.deepEqual((await p.salvata()).foglio.finestre[0].classi_spente, ['IFCWINDOW']);
  await p.apriSezione('foglio');
  await p.campo('formato', 'A1');
  assert.deepEqual((({ larga, alta }) => [larga, alta])((await p.salvata()).foglio.carta), [841, 594]);
  await p.campo('formato', 'lungo');
  await p.campo('carta-larga', '1200');
  assert.deepEqual((({ nome, larga, alta }) => [nome, larga, alta])((await p.salvata()).foglio.carta), ['lungo', 1200, 297]);
  await p.campo('formato', 'A3');
  await p.apriSezione('penne');
  await p.premi('Bianco e nero');
  assert.equal((await p.salvata()).foglio.penne.quote.colore, '#000000');
  await p.apriSezione('cartiglio');
  await p.campo('campo-progettista', 'Ing. Prova');
  assert.equal((await p.salvata()).foglio.campi.progettista, 'Ing. Prova');
  await p.scatta('7_penne');
});

if (fs.existsSync(new URL('../../src/web/dati/lenti.ts', import.meta.url))) await prova('finestra e legenda con i colori di una lente', async (p) => {
  S.stato.lenti = [{ id: 'len-1', titolo: 'Muri e finestre', condivisa: true, mia: true, sede_id: null, dati: { formato: 1, altri: { colore: null, opacita: 1 }, regole: [
    { nome: 'Muri', filtri: [{ campo: 'classe', op: '=', valore: 'IfcWall' }], modo: 'tutti', colore: '#e02020', opacita: 1 },
    { nome: 'Scala', filtri: [{ campo: 'classe', op: '=', valore: 'IfcStairFlight' }], modo: 'tutti', colore: '#1040e0', opacita: 0 }] } }];
  await apri(p, tavola([pianta({ lente: 'len-1' })]));
  await disegnata(p);
  await p.premi('Legenda di una lente');
  await p.clic(200, 40);
  assert.equal((await p.salvata()).foglio.annotazioni[0].lente, 'len-1');
  const rossi = await p.cornice.evaluate(() => {
    const c = document.querySelector('.carta-tela canvas');
    const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let i = 0; i < d.length; i += 4) if (d[i] > 180 && d[i + 1] < 110 && d[i + 2] < 110) n++;
    return n;
  });
  assert.ok(rossi > 300, `muri rossi: ${rossi}`);
  await p.scatta('14_lente');
});

await prova('stampa in PDF in scala vera', async (p) => {
  await apri(p, tavola([pianta()]));
  await disegnata(p);
  await p.cornice.evaluate(() => {
    const vero = URL.createObjectURL;
    URL.createObjectURL = (b) => { if (b.type === 'application/pdf') window.fatto = b; return vero.call(URL, b); };
    HTMLAnchorElement.prototype.click = function () { window.nome = this.download; };
  });
  await p.premi('Stampa in PDF');
  await p.cornice.waitForFunction(() => window.fatto && window.nome, { timeout: 60_000 });
  const dati = Buffer.from(await p.cornice.evaluate(async () => [...new Uint8Array(await window.fatto.arrayBuffer())]));
  assert.equal(await p.cornice.evaluate(() => window.nome), 'A-1_Prova.pdf');
  assert.equal(dati.subarray(0, 5).toString(), '%PDF-');
  if (foto) fs.writeFileSync(path.join(foto, 'tavola.pdf'), dati);
});

await prova('segnalazione sul foglio, conflitto e salvataggio non riuscito', async (p) => {
  p.attesi = /409|503/;
  const t = tavola([pianta()]);
  S.stato.segnalazioni.push({ id: 's-vecchia', numero: 7, titolo: 'Già aperta', stato: 'Aperta', tavola: { tavola_id: t.id, x: 200, y: 200 } });
  await apri(p, t);
  await disegnata(p);
  await p.premi('Segnalazione');
  await p.clic(100, 70);
  await p.cornice.waitForSelector('dialog[open]');
  await p.cornice.type('dialog input', 'Manca una porta');
  await p.premi('Crea', 'dialog');
  await pausa(200);
  const s = S.stato.segnalazioni.at(-1);
  assert.equal(s.titolo, 'Manca una porta');
  assert.equal(s.tavola.tavola_id, t.id);
  assert.ok(Math.abs(s.tavola.x - 100) < 1 && Math.abs(s.tavola.y - 70) < 1);
  assert.equal((await p.salvata()).foglio.annotazioni[0].segnalazione, s.id);
  await p.clic(200, 200);
  await p.cornice.waitForFunction(() => document.querySelector('dialog[open]')?.innerText.includes('Già aperta'));
  await p.scatta('8_segnalazione');
  await p.premi('Chiudi', 'dialog');
  // l'archivio non risponde: si dice e si riprova
  S.stato.guasto = true;
  await p.clic(130, 50);
  await p.tasto('ArrowRight');
  await p.cornice.waitForFunction(() => document.querySelector('.carta-stato.errore'), { timeout: 10_000 });
  S.stato.guasto = false;
  await p.premi('Riprova', '.carta-barra');
  assert.equal((await p.salvata()).foglio.finestre[0].x, 41);
  // un altro salva: niente sovrascrittura
  t.aggiornato_il = 'altro';
  await p.cornice.focus('.carta-tela canvas:last-child');
  await p.tasto('ArrowRight');
  await p.cornice.waitForFunction(() => document.querySelector('dialog[open]')?.innerText.includes('Qualcun altro'), { timeout: 10_000 });
  await p.scatta('9_conflitto');
  assert.equal(t.foglio.finestre[0].x, 41);
  await p.premi('Salva come copia', 'dialog');
  await p.cornice.waitForFunction(() => document.querySelector('[data-k="tavola-titolo"]')?.value === 'Prova (copia)');
  assert.equal(S.stato.tavole.at(-1).foglio.finestre[0].x, 42);
});

await prova('con «Mostra» si guarda soltanto', async (p) => {
  const t = tavola([pianta()]);
  await apri(p, t, { permesso: 'mostra' });
  await disegnata(p);
  await p.trascina([110, 80], [150, 100]);
  await p.pagina.keyboard.press('Delete');
  await pausa(300);
  assert.equal(await p.cornice.$('[data-guida="carta-nuova-finestra"]'), null);
  assert.equal(await p.cornice.$('[data-guida="carta-stampa"]'), null);
  assert.ok(!S.stato.richieste.some((r) => r === `PATCH /api/v1/bim/tavole/${t.id}`));
  await p.scatta('10_mostra');
});

await prova('dal pannello Tavole allo spazio carta', async (p) => {
  await p.manda({ tipo: 'apri', versioni: [V1], modo: 'tavole', permesso: 'usa', tema: 'chiaro', sede_id: 1 });
  await p.attendi('caricato');
  await p.premi('Genera la tavola');
  await p.premi('Porta nello spazio carta');
  await p.cornice.waitForSelector('dialog[open]');
  await p.premi('Crea', 'dialog');
  await p.cornice.waitForSelector('.foglio.carta:not([hidden])');
  await disegnata(p);
  assert.equal(S.stato.tavole.at(-1).foglio.finestre[0].soggetto.piano, 'Piano terra');
  await p.scatta('11_da_tavole');
});

await prova('telefono: si vede, si sposta, si ingrandisce con due dita e si commenta', async (p) => {
  const t = tavola([pianta()]);
  await apri(p, t);
  await disegnata(p);
  await p.scatta('12_telefono');
  assert.ok((await p.cornice.evaluate(() => document.documentElement.scrollWidth)) <= 360, 'esce dallo schermo');
  const perc = () => p.cornice.$eval('.carta-zoom', (e) => parseInt(e.innerText, 10));
  const prima = await perc();
  const [cx, cy] = await p.px(210, 150);
  const cdp = await p.pagina.createCDPSession();
  const dita = (d) => [{ x: cx - d, y: cy, id: 1 }, { x: cx + d, y: cy, id: 2 }];
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: dita(20) });
  for (const d of [30, 40, 50, 60]) await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: dita(d) });
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await pausa(200);
  assert.ok((await perc()) > prima * 2, `pizzico: da ${prima}% a ${await perc()}%`);
  // trascinando sopra una finestra non scelta scorre il foglio, non la finestra
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: cx, y: cy, id: 1 }] });
  for (const d of [10, 30, 50]) await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: cx - d, y: cy, id: 1 }] });
  await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
  await pausa(200);
  assert.ok(!S.stato.richieste.some((r) => r === `PATCH /api/v1/bim/tavole/${t.id}`));
  await p.premi('Segnalazione');
  await p.pagina.touchscreen.tap(cx, cy);
  await p.cornice.waitForSelector('dialog[open]');
  await p.scatta('13_telefono_commento');
}, { larga: 360, alta: 740 });

console.log(`${riuscite} riuscite, ${fallite.length} fallite${fallite.length ? `: ${fallite.join('; ')}` : ''}`);
await browser.close();
S.server.close();
process.exit(fallite.length ? 1 : 0);
