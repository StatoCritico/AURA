// Prove dei rilievi (nuvole di punti) nel visualizzatore, in un browser vero e con i punti preparati dal codice del worker.
//
//   npm run build && node tests/web/prova_nuvole.mjs [cartella degli screenshot] [punti della nuvola grande, es. 25000000]
//
// Oltre a ciò che serve a prova.mjs: Python con numpy, lazrs e pye57 (variabile PYTHON). Con il secondo argomento si misurano anche
// tempi, memoria e fotogrammi con una nuvola grande (senza scheda grafica i fotogrammi sono quelli di un disegno via software).
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { allinea, applica } from '../../src/web/dati/allinea.ts';
import { apriBrowser, apriPagina, apriVoce, pausa } from './browser.mjs';
import { avvia } from './server_finto.mjs';

const qui = path.dirname(fileURLToPath(import.meta.url));
const radice = path.resolve(qui, '../../..');
const foto = process.argv[2] ? path.resolve(process.argv[2]) : null;
const grande = Number(process.argv[3]) || 0;
if (foto) fs.mkdirSync(foto, { recursive: true });
const cartella = path.join(os.tmpdir(), 'aura_nuvole_prove');
fs.mkdirSync(cartella, { recursive: true });

const SPOSTATA = [1, -0.6, 0.4, 5];
const rilievi = [];
function rilievo(titolo, ifc, punti, sposta = '0,0,0,0', est = 'las') {
  const base = path.join(cartella, `${ifc}_${punti}_${sposta}`);
  const dati = `${base}.dati`;
  if (!fs.existsSync(path.join(dati, 'indice.json'))) {
    execFileSync(process.execPath, [path.join(qui, '../genera_nuvole.mjs'), path.join(qui, 'modelli', `${ifc}.ifc`), `${base}.${est}`, String(punti), '2', sposta], { stdio: 'inherit' });
    const r = execFileSync(process.env.PYTHON ?? 'python3', ['-m', 'common.bim.nuvole_prepara', JSON.stringify({
      sorgente: `${base}.${est}`, uscita: dati, temporanei: `${base}.tmp`, passo_mm: 5, punti_massimi: 30_000_000 })],
    { cwd: radice, env: { ...process.env, PYTHONPATH: [radice, process.env.PYTHONPATH].filter(Boolean).join(':') } });
    console.log(String(r).trim().split('\n').at(-1));
    fs.rmSync(`${base}.${est}`);
  }
  const indice = JSON.parse(fs.readFileSync(path.join(dati, 'indice.json'), 'utf8'));
  const r = { id: randomUUID(), titolo, data_rilievo: '2026-03-04', eseguito_da: 'Prova', punti: indice.punti, stato: 'pronto', errore: null, avanzamento: 100,
    impronta: randomUUID(), allineamento: null, statistiche: { passo_mm: indice.passo_mm } };
  rilievi.push(r);
  dove.set(r.id, dati);
  return r;
}
const dove = new Map();
const EDIFICIO = rilievo('Edificio rilevato', 'edificio_v1', 400_000);
const STORTO = rilievo('Rilievo spostato', 'edificio_v1', 400_002, SPOSTATA.join(','));
const LONTANO = rilievo('Rilievo geografico', 'lontano', 200_000, '0,0,0,0', 'ply');
rilievi.push({ ...EDIFICIO, id: randomUUID(), titolo: 'In preparazione', impronta: null, stato: 'in_corso', avanzamento: 40 });
const GRANDE = grande ? rilievo('Rilievo grande', 'edificio_v1', grande) : null;

const visto = { blocchi: 0, byte: 0, salvati: [], guasti: 0 };
async function gestore(req, res, [voce, id, cosa, impronta, tratto]) {
  if (voce !== 'nuvole') return false;
  const json = (x, stato = 200) => { res.writeHead(stato, { 'Content-Type': 'application/json' }).end(JSON.stringify(x)); return true; };
  if (!id) return json(rilievi);
  const r = rilievi.find((x) => x.id === id);
  if (cosa === 'indice') { res.writeHead(200, { 'Content-Type': 'application/json' }).end(fs.readFileSync(path.join(dove.get(id), 'indice.json'))); return true; }
  if (cosa === 'blocchi') {
    assert.equal(impronta, r.impronta);
    if (visto.guasti > 0) { visto.guasti--; return json({ detail: 'guasto di prova' }, 500); }
    const [da, a] = tratto.split('-').map(Number);
    const fd = fs.openSync(path.join(dove.get(id), 'punti.bin'), 'r');
    const b = Buffer.alloc(a - da);
    fs.readSync(fd, b, 0, a - da, da);
    fs.closeSync(fd);
    visto.blocchi++; visto.byte += b.length;
    res.writeHead(200, { 'Content-Type': 'application/octet-stream', 'Cache-Control': 'no-store' }).end(b);
    return true;
  }
  if (cosa === 'allineamento') {
    let t = '';
    for await (const x of req) t += x;
    const v = JSON.parse(t);
    visto.salvati.push(v);
    r.allineamento = v.modo === 'file' ? null : v.modo === 'punti' ? allinea(v.coppie) : v;
    return json(r);
  }
  return json({ detail: 'Non trovato' }, 404);
}

const S = await avvia(0, [], gestore);
const [V1, , , LON] = S.versioni;
const browser = await apriBrowser();
const solo = process.env.SOLO ? new RegExp(process.env.SOLO) : null;
let riuscite = 0;
const fallite = [];
async function prova(nome, f, opzioni) {
  if (solo && !solo.test(nome)) return;
  const p = await apriPagina(browser, S.porta, opzioni);
  try {
    await f(Object.assign(p, attrezzi(p)));
    const brutti = p.errori.filter((e) => !/GPU stall|GL_CLOSE_PATH|ERR_ABORTED/.test(e) && !(p.guasto && /500/.test(e)));
    assert.deepEqual(brutti, [], 'errori in console');
    assert.deepEqual(p.esterne, [], 'richieste a siti esterni');
    riuscite++;
    console.log(`ok   ${nome}`);
  } catch (e) {
    fallite.push(nome);
    console.log(`NO   ${nome}\n${e.stack}\n${p.errori.join('\n')}`);
    await p.pagina.screenshot({ path: path.join(foto ?? '/tmp', `errore_nuvole_${fallite.length}.png`) }).catch(() => {});
  }
  await p.pagina.close();
}
function attrezzi(p) {
  const { pagina, cornice } = p;
  const x = {
    scatta: async (nome) => { if (foto) await pagina.screenshot({ path: path.join(foto, `${nome}.png`) }); },
    apri: async (versioni, altro = {}) => {
      await p.dimentica('caricato');
      await p.manda({ tipo: 'apri', versioni, permesso: 'usa', tema: 'chiaro', ...altro });
      await p.attendi('caricato');
      await pausa(800);
    },
    premi: async (testo) => {
      const b = await cornice.waitForFunction((t) => [...document.querySelectorAll('button')].filter((y) => y.offsetParent && !y.disabled)
        .find((y) => (y.innerText.trim() || y.getAttribute('aria-label')) === t || y.getAttribute('aria-label') === t || y.title === t), { timeout: 10_000 }, testo);
      await b.click();
      await pausa(200);
    },
    // all'apertura l'elenco si rilegge e il pannello si ridisegna: si aspetta che sia fermo
    pannello: async () => { await apriVoce(cornice, 'nuvole'); await cornice.waitForSelector('.pannello-corpo .scheda'); await pausa(500); },
    accendi: async (titolo) => {
      const i = await cornice.waitForFunction((t) => [...document.querySelectorAll('.interruttore')].find((y) => y.innerText.trim() === t)?.querySelector('input'), {}, titolo);
      await i.click();
    },
    fermo: async (ms = 60_000) => {
      await cornice.waitForFunction(() => document.querySelector('[data-stato-nuvole]')?.dataset.statoNuvole === 'fermo', { timeout: ms });
      await pausa(400);
    },
    testo: () => cornice.$eval('.pannello-corpo', (e) => e.innerText),
    vista: async () => { await p.dimentica('stato'); await p.manda({ tipo: 'stato?' }); return (await p.attendi('stato')).dati; },
    /** punto della pagina dove si vede un punto dell'IFC */
    proietta: async (q) => {
      const { camera: c } = await x.vista();
      const t = await cornice.$eval('.tela', (e) => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, l: r.width, a: r.height }; });
      const meno = (a, b) => a.map((v, k) => v - b[k]);
      const per = (a, b) => a.reduce((s, v, k) => s + v * b[k], 0);
      const croce = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
      const uno = (a) => a.map((v) => v / Math.hypot(...a));
      const z = uno(meno(c.bersaglio, c.posizione));
      const d = uno(croce(z, [0, 0, 1]));
      const s = croce(d, z);
      const v = meno(q, c.posizione);
      const k = t.a / 2 / Math.tan((45 * Math.PI) / 360) / per(v, z);
      return [t.x + t.l / 2 + per(v, d) * k, t.y + t.a / 2 - per(v, s) * k];
    },
    pixel: async () => {
      await p.dimentica('viewpoint');
      await p.manda({ tipo: 'viewpoint?' });
      const { immagine } = await p.attendi('viewpoint');
      return pagina.evaluate(async (u) => {
        const i = new Image(); i.src = u; await i.decode();
        const c = new OffscreenCanvas(i.width, i.height); const g = c.getContext('2d'); g.drawImage(i, 0, 0);
        const d = g.getImageData(0, 0, i.width, i.height).data;
        let pieni = 0, rossi = 0;
        const conta = new Set();
        for (let k = 0; k < d.length; k += 4) {
          const [r, v, b] = [d[k], d[k + 1], d[k + 2]];
          if (Math.abs(r - 0xf3) + Math.abs(v - 0xf4) + Math.abs(b - 0xf9) > 24) { pieni++; conta.add((r >> 4) << 8 | (v >> 4) << 4 | b >> 4); }
          if (r > 180 && v < 90 && b < 90) rossi++;
        }
        return { pieni: pieni / (d.length / 4), rossi, colori: conta.size };
      }, immagine);
    },
  };
  return x;
}

const tetto = S.indice(V1.id).elementi.filter((e) => e.box && /Slab|Roof/.test(e.classe)).reduce((a, b) => (a.box[5] > b.box[5] ? a : b)).box;
const ANGOLI = [[tetto[3], tetto[1], tetto[5]], [tetto[3], tetto[4], tetto[5]], [tetto[0], tetto[1], tetto[5]]];
const spostata = { rotazione: SPOSTATA[3], perno: [0, 0, 0], traslazione: SPOSTATA.slice(0, 3) };

await prova('senza rilievi accesi non si chiede e non si disegna niente', async (p) => {
  await p.apri([V1]);
  const n = S.stato.richieste.filter((r) => r.includes('/nuvole')).length;
  assert.equal(n, 0, 'nemmeno l\'elenco, finché non si apre il pannello');
  await p.pannello();
  const t = await p.testo();
  assert.match(t, /rilievo del 04\/03\/2026 · Prova · \d/);
  assert.match(t, /In preparazione \(40%\)/);
  assert.equal(visto.blocchi, 0);
});

await prova('accende un rilievo sopra il modello, ne cambia l\'aspetto, lo taglia e lo spegne', async (p) => {
  await p.apri([V1]);
  await p.pannello();
  assert.equal((await p.vista()).nuvole, undefined);
  await p.accendi('Edificio rilevato');
  await p.fermo();
  await p.scatta('nuvole_01_sopra_il_modello');
  assert.match(await p.testo(), /punti a video/);
  assert.ok(await p.cornice.$('[data-guida=nuvole-accendi]') && await p.cornice.$('[data-guida=nuvole-allinea]') && await p.cornice.$('[data-guida=nuvole-dimensione]'));
  // solo la nuvola: il modello spento
  await apriVoce(p.cornice, 'Modelli');
  await p.accendi('Edificio di prova v1');
  await pausa(1500);
  const veri = await p.pixel();
  assert.ok(veri.pieni > 0.05 && veri.colori > 8, JSON.stringify(veri));
  await p.scatta('nuvole_02_da_sola');
  await apriVoce(p.cornice, 'nuvole');
  const menu = await p.cornice.waitForSelector('.pannello-corpo select');
  await menu.select('quota');
  await pausa(500);
  const quota = await p.pixel();
  assert.ok(quota.rossi > veri.rossi + 200, JSON.stringify([veri, quota]));
  assert.match(await p.testo(), /-?0,\d\d m[\s\S]*6,\d\d m/);
  await p.scatta('nuvole_03_quota');
  // più grandi coprono di più, in trasparenza di meno
  const muovi = (nome, v) => p.cornice.$eval(`input[aria-label="${nome}"]`, (e, x) => { e.value = x; e.dispatchEvent(new Event('input')); }, v);
  await muovi('Dimensione dei punti', 6);
  await pausa(600);
  const grossi = await p.pixel();
  await muovi('Trasparenza', 70);
  await pausa(600);
  const chiari = await p.pixel();
  assert.ok(grossi.pieni >= quota.pieni && chiari.pieni < grossi.pieni * 0.8, JSON.stringify([quota, grossi, chiari]));
  await muovi('Trasparenza', 0);
  // il taglio del visualizzatore vale anche per i punti
  await apriVoce(p.cornice, 'Sezioni');
  await p.premi('Orizzontale');
  await pausa(800);
  const tagliata = await p.pixel();
  assert.ok(tagliata.rossi < 20 && grossi.rossi > 200, JSON.stringify([grossi, tagliata]));
  await p.scatta('nuvole_04_taglio');
  // la vista salvata ricorda il rilievo acceso
  assert.deepEqual((await p.vista()).nuvole, [EDIFICIO.id]);
  await p.pannello();
  await p.accendi('Edificio rilevato');
  await pausa(500);
  assert.ok((await p.pixel()).pieni < 0.01);
  assert.deepEqual((await p.vista()).nuvole, []);
});

await prova('misura fra due punti della nuvola', async (p) => {
  await p.apri([V1], { nuvole: [EDIFICIO.id] });
  await p.fermo();
  await p.premi('Misura fra due punti');
  for (const a of ANGOLI.slice(0, 2)) await p.pagina.mouse.click(...await p.proietta(a));
  await pausa(400);
  const t = /(\d+,\d+) m\s*in pianta (\d+,?\d*) · dislivello (-?\d+,?\d*)/.exec(await p.testo());
  assert.ok(t, await p.testo());
  const attesa = Math.abs(tetto[4] - tetto[1]);
  assert.ok(Math.abs(Number(t[1].replace(',', '.')) - attesa) < 0.12, `${t[1]} invece di ${attesa}`);
  await p.scatta('nuvole_05_misura');
  await p.pagina.keyboard.press('Escape');
  await p.premi('Togli la misura');
  assert.doesNotMatch(await p.testo(), /in pianta/);
});

await prova('allinea un rilievo spostato toccando tre coppie di punti', async (p) => {
  await p.apri([V1], { nuvole: [STORTO.id] });
  const t0 = await p.cornice.$eval('.tela', (e) => { const r = e.getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; });
  await p.pagina.mouse.move(...t0);
  await p.pagina.mouse.wheel({ deltaY: 600 }); // più lontano: anche la nuvola spostata sta tutta nel disegno
  await pausa(1500);
  await p.fermo();
  await p.scatta('nuvole_06_spostata');
  await p.premi('Allinea al modello');
  await p.premi('Tocca i punti');
  for (const a of ANGOLI) {
    // dopo la seconda coppia la nuvola è già al suo posto: si legge dove sta adesso
    const n = visto.anteprima ? a : applica(spostata, a);
    const chiede = (t) => p.cornice.waitForFunction((x) => document.querySelector('.avviso-riga')?.innerText.includes(x), { timeout: 20_000 }, t);
    const k = ANGOLI.indexOf(a) + 1;
    await p.pagina.mouse.click(...await p.proietta(n));
    await chiede(`Punto ${k}: ora`);
    await p.pagina.mouse.click(...await p.proietta(a));
    await chiede(`Punto ${k + 1}: toccalo`);
    await pausa(500);
    visto.anteprima = a === ANGOLI[1];
  }
  await p.scatta('nuvole_07_coppie');
  const t = await p.testo();
  assert.match(t, /Punto 3\s*scarto/);
  await p.premi('Smetti di toccare');
  await p.premi('Salva');
  await pausa(600);
  const v = visto.salvati.at(-1);
  assert.equal(v.coppie.length, 3);
  const a = STORTO.allineamento;
  const errori = v.coppie.map((c, i) => ({ nuvola: Math.hypot(...applica(spostata, ANGOLI[i]).map((x, k) => x - c.nuvola[k])), modello: Math.hypot(...ANGOLI[i].map((x, k) => x - c.modello[k])) }));
  assert.ok(Math.abs(a.rotazione + SPOSTATA[3]) < 1.5, `rotazione ${a.rotazione}`);
  assert.ok(a.errore_mm < 100, `errore ${a.errore_mm} ${JSON.stringify(errori)} ${JSON.stringify(v.coppie)}`);
  // ogni punto della nuvola torna sul modello
  for (const q of ANGOLI) assert.ok(Math.hypot(...applica(a, applica(spostata, q)).map((x, k) => x - q[k])) < 0.15);
  assert.match(await p.testo(), /Allineata con 3 coppie di punti, errore/);
  await p.scatta('nuvole_08_allineata');
  // a mano, poi annulla
  await p.premi('Allinea al modello');
  await p.cornice.$eval('.allinea details', (d) => { d.open = true; });
  await p.cornice.$eval('input[aria-label="Sposta in Z (m)"]', (e) => { e.value = '5'; e.dispatchEvent(new Event('change')); });
  await pausa(400);
  assert.doesNotMatch(await p.testo(), /Punto 3/);
  await p.premi('Annulla');
  assert.equal(visto.salvati.length, 1);
  assert.match(await p.testo(), /Allineata con 3 coppie/);
});

await prova('coordinate geografiche: la nuvola sta sul modello, anche da sola', async (p) => {
  await p.apri([LON], { nuvole: [LONTANO.id] });
  await p.fermo();
  await p.scatta('nuvole_09_geografiche');
  const box = S.indice(LON.id).elementi.filter((e) => e.box).map((e) => e.box);
  const alto = box.reduce((a, b) => (a[5] > b[5] ? a : b));
  // lo stesso angolo toccato sulla nuvola e sul modello: distanza di pochi centimetri
  await p.premi('Allinea al modello');
  await p.premi('Tocca i punti');
  for (const q of [[alto[3], alto[1], alto[5]], [alto[0], alto[1], alto[5]]]) {
    const xy = await p.proietta(q);
    await p.pagina.mouse.click(...xy);
    await pausa(500);
    await p.pagina.mouse.click(...xy);
    await pausa(2500);
  }
  await p.premi('Smetti di toccare');
  await p.premi('Salva');
  await pausa(500);
  for (const { nuvola, modello } of visto.salvati.at(-1).coppie) {
    assert.ok(Math.hypot(...nuvola.map((v, k) => v - modello[k])) < 0.1, JSON.stringify([nuvola, modello]));
  }
  LONTANO.allineamento = null;
});

await prova('un rilievo si apre anche senza modelli, e resta al suo posto se poi se ne apre uno', async (p) => {
  await p.apri([], { nuvole: [LONTANO.id] });
  await p.fermo();
  const sola = await p.pixel();
  assert.ok(sola.pieni > 0.02 && sola.colori > 3, JSON.stringify(sola));
  await p.scatta('nuvole_10_senza_modelli');
  const c = (await p.vista()).camera;
  const r = JSON.parse(fs.readFileSync(path.join(dove.get(LONTANO.id), 'indice.json'))).riquadro;
  assert.ok(Math.hypot(c.bersaglio[0] - (r[0] + r[3]) / 2, c.bersaglio[1] - (r[1] + r[4]) / 2) < 5, JSON.stringify(c));
  await p.apri([LON], { nuvole: [LONTANO.id] });
  await p.fermo();
  await p.manda({ tipo: 'vista', dati: { ...(await p.vista()), camera: c } });
  await pausa(1500);
  await p.scatta('nuvole_11_poi_il_modello');
  assert.ok((await p.pixel()).pieni > sola.pieni * 0.9);
}, { larga: 1000 });

await prova('un blocco che non arriva si richiede; chi ha «Mostra» non allinea; telefono', async (p) => {
  p.guasto = true;
  visto.guasti = 3;
  await p.apri([V1], { nuvole: [EDIFICIO.id], permesso: 'mostra' });
  await p.pannello(); // sul telefono non si apre da solo: prima il disegno
  await pausa(2500);
  await p.fermo();
  assert.equal(visto.guasti, 0);
  const t = await p.testo();
  assert.match(t, /Misura fra due punti/);
  assert.doesNotMatch(t, /Allinea al modello/);
  assert.equal(await p.cornice.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await p.scatta('nuvole_12_telefono');
}, { larga: 360, alta: 740 });

if (GRANDE) {
  await prova('nuvola grande: tempi, memoria, fotogrammi', async (p) => {
    const misura = (s) => p.cornice.evaluate(async (secondi) => {
      const t = document.querySelector('.tela');
      const r = t.getBoundingClientRect();
      const manda = (tipo, x, y) => t.querySelector('canvas').dispatchEvent(new PointerEvent(tipo, { pointerId: 1, pointerType: 'mouse', button: 0, buttons: 1, clientX: x, clientY: y, bubbles: true, isPrimary: true }));
      const cx = r.x + r.width / 2, cy = r.y + r.height / 2;
      manda('pointerdown', cx, cy);
      const inizio = performance.now();
      let n = 0;
      while (performance.now() - inizio < secondi * 1000) {
        await new Promise((f) => requestAnimationFrame(f));
        n++;
        document.dispatchEvent(new PointerEvent('pointermove', { pointerId: 1, pointerType: 'mouse', buttons: 1, clientX: cx + n * 3, clientY: cy, bubbles: true, isPrimary: true }));
      }
      document.dispatchEvent(new PointerEvent('pointerup', { pointerId: 1, pointerType: 'mouse', clientX: cx, clientY: cy, bubbles: true, isPrimary: true }));
      return n / secondi;
    }, s);
    await p.apri([V1]);
    const senza = await misura(5);
    Object.assign(visto, { blocchi: 0, byte: 0 });
    const inizio = Date.now();
    await p.pannello();
    await p.accendi('Rilievo grande');
    await p.cornice.waitForFunction(() => /punt/.test(document.querySelector('[data-stato-nuvole]')?.innerText ?? '') && !/^0 punti/.test(document.querySelector('[data-stato-nuvole]').innerText));
    const primi = Date.now() - inizio;
    await p.fermo(120_000);
    const pieno = Date.now() - inizio;
    // l'automatico parte basso senza scheda grafica: si misura anche con due milioni di punti fissi
    const punti = (v) => p.cornice.evaluate((x) => { const m = document.querySelectorAll('.pannello-corpo select')[1]; m.value = x; m.dispatchEvent(new Event('change')); }, v);
    const stato = await p.cornice.$eval('[data-stato-nuvole]', (e) => e.innerText);
    const con = [];
    const aVideo = [];
    for (let k = 0; k < 4; k++) { con.push(await misura(6)); aVideo.push(await p.cornice.$eval('[data-stato-nuvole]', (e) => e.innerText)); }
    await punti('2000000');
    await pausa(1500);
    await p.fermo(120_000);
    const fissi = [await p.cornice.$eval('[data-stato-nuvole]', (e) => e.innerText), await misura(6)];
    const dopo = await p.cornice.$eval('[data-stato-nuvole]', (e) => e.innerText);
    const mem = await p.pagina.metrics();
    console.log(JSON.stringify({ primi_punti_ms: primi, tutto_ms: pieno, blocchi: visto.blocchi, mb: Math.round(visto.byte / 1048576), stato, fps_senza: senza,
      fps_con: con.map((x) => Math.round(x * 10) / 10), a_video: aVideo, fissi, dopo, heap_mb: Math.round(mem.JSHeapUsedSize / 1048576) }));
    await p.scatta('nuvole_13_grande');
  });
}

await browser.close();
S.server.close();
console.log(`${riuscite} riuscite, ${fallite.length} non riuscite${S.stato.violazioni?.length ? `, violazioni della CSP: ${S.stato.violazioni}` : ''}`);
process.exit(fallite.length ? 1 : 0);
