// Prove delle piante DXF sotto il modello e di «Correggi in Excel» in Esplora, in un browser vero, con il disegno letto dal codice del worker.
//
//   npm run build && PYTHON=…/venv/bin/python node tests/web/prova_piante.mjs [cartella degli screenshot]
//
// Oltre a ciò che serve a prova.mjs: Python con ezdxf (variabile PYTHON).
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { applica, duePunti, UNITA } from '../../src/web/dati/pianta_dxf.ts';
import { apriBrowser, apriPagina, apriVoce, pausa } from './browser.mjs';
import { avvia } from './server_finto.mjs';

const radice = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..');
const foto = process.argv[2] ? path.resolve(process.argv[2]) : null;
if (foto) fs.mkdirSync(foto, { recursive: true });
const cartella = fs.mkdtempSync(path.join(os.tmpdir(), 'aura_piante_'));

const piante = [];
const disegni = new Map();
const salvati = [];
async function gestore(req, res, [voce, id, cosa, impronta]) {
  if (voce !== 'piante') return false;
  const json = (x, stato = 200) => { res.writeHead(stato, { 'Content-Type': 'application/json' }).end(JSON.stringify(x)); return true; };
  if (!id) return json(piante);
  const r = piante.find((x) => x.id === id);
  if (cosa === 'disegno') {
    assert.equal(impronta, r.impronta);
    res.writeHead(200, { 'Content-Type': 'application/octet-stream' }).end(disegni.get(id));
    return true;
  }
  let t = '';
  for await (const x of req) t += x;
  const v = JSON.parse(t);
  salvati.push([req.method, cosa ?? '', v]);
  if (v.revisione !== r.revisione) return json({ detail: 'Intanto un altro utente ha cambiato questa pianta' }, 409);
  r.revisione++;
  if (cosa === 'posizione') r.posizione = v.modo === 'file' ? null : duePunti(v.disegno, v.modello, UNITA[r.unita], v.tieni_scala);
  else Object.assign(r, v, { revisione: r.revisione });
  return json(r);
}
const S = await avvia(0, [], gestore);
const [V1] = S.versioni;
// il tetto sporge dai muri: dall'alto si toccano i suoi angoli
const piani = S.indice(V1.id).piani;
const ingombro = S.indice(V1.id).elementi.filter((e) => e.box && e.classe !== 'IfcSpace').reduce((b, e) => [0, 1, 2, 3, 4, 5].map((k) => (k < 3 ? Math.min : Math.max)(b[k], e.box[k])), [1e9, 1e9, 1e9, -1e9, -1e9, -1e9]);
console.log('piani', piani.map((p) => `${p.nome} ${p.quota}`).join(', '), 'ingombro', ingombro.map((v) => v.toFixed(2)).join(' '));

/** Un DXF in millimetri con l'ingombro del modello; `sposta` in metri e gradi, `scala` per provare l'avviso. */
function pianta(titolo, { sposta = [0, 0, 0], quota = 0, scala = 1 } = {}) {
  const base = path.join(cartella, randomUUID());
  const esito = JSON.parse(execFileSync(process.env.PYTHON ?? 'python3', ['-c', `
import json, math, sys, ezdxf
from pathlib import Path
from common.bim import piante as P
b, (dx, dy, g), k, uscita = json.loads(sys.argv[1])
d = ezdxf.new('R2010'); d.header['$INSUNITS'] = 4; m = d.modelspace()
d.layers.add('MURI', color=7); d.layers.add('ASSI', color=1); d.layers.add('ARREDI', color=3); d.layers.add('TESTI', color=5)
a = math.radians(g)
def q(x, y): return ((math.cos(a) * x - math.sin(a) * y + dx) * 1000 * k, (math.sin(a) * x + math.cos(a) * y + dy) * 1000 * k)
x0, y0, _, x1, y1, _ = b
m.add_lwpolyline([q(x0, y0), q(x1, y0), q(x1, y1), q(x0, y1)], close=True, dxfattribs={'layer': 'MURI'})
for i in range(1, 8): m.add_line(q(x0 - 2, y0 + (y1 - y0) * i / 8), q(x1 + 2, y0 + (y1 - y0) * i / 8), dxfattribs={'layer': 'ASSI'})
m.add_circle(q((x0 + x1) / 2, (y0 + y1) / 2), 1500, dxfattribs={'layer': 'ARREDI'})
m.add_text('Atrio d’ingresso', dxfattribs={'layer': 'TESTI', 'height': 900, 'rotation': g}).set_placement(q(x0 + 1, y0 - 3))
d.saveas(uscita + '.dxf')
print(json.dumps(P.prepara(Path(uscita + '.dxf'), Path(uscita + '.bin'))))
`, JSON.stringify([ingombro, sposta, scala, base])], { cwd: radice, encoding: 'utf8' }));
  const r = { id: randomUUID(), titolo, piano: null, quota, nome_file: 'pianta.dxf', stato: 'pronto', errore: null, impronta: randomUUID(), unita_file: esito.unita_file, unita: esito.unita,
    metri_per_unita: 0.001, misura_m: [(esito.riquadro[2] - esito.riquadro[0]) / 1000, (esito.riquadro[3] - esito.riquadro[1]) / 1000], avviso_scala: null, layer: esito.layer, aspetto: null,
    posizione: null, statistiche: { avvisi: [] }, revisione: 1 };
  disegni.set(r.id, fs.readFileSync(`${base}.bin`));
  piante.push(r);
  return r;
}
const GIUSTA = pianta('Pianta giusta');
const STORTA = pianta('Pianta storta', { sposta: [120, -45, 25] });
const GRANDE = pianta('Pianta fuori scala', { sposta: [3, 2, 0], scala: 1.1 });
piante.push({ ...GIUSTA, id: randomUUID(), titolo: 'In lettura', impronta: null, stato: 'in_corso' });

const browser = await apriBrowser();
const fallite = []; let riuscite = 0;
async function prova(nome, f) {
  if (process.env.SOLO && !new RegExp(process.env.SOLO).test(nome)) return;
  const p = await apriPagina(browser, S.porta);
  try {
    await f(Object.assign(p, attrezzi(p)));
    assert.deepEqual(p.errori.filter((e) => !/GPU stall|GL_CLOSE_PATH|ERR_ABORTED/.test(e) && !(p.guasto && /409/.test(e))), [], 'errori in console');
    assert.deepEqual(p.esterne, [], 'richieste a siti esterni');
    riuscite++;
    console.log(`ok   ${nome}`);
  } catch (e) {
    fallite.push(nome);
    console.log(`NO   ${nome}\n${e.stack}\n${p.errori.join('\n')}`);
    await p.pagina.screenshot({ path: path.join(foto ?? '/tmp', `errore_piante_${fallite.length}.png`) }).catch(() => {});
  }
  await p.pagina.close();
}
function attrezzi(p) {
  const { pagina, cornice } = p;
  const x = {
    scatta: async (nome) => { if (foto) await pagina.screenshot({ path: path.join(foto, `${nome}.png`) }); },
    apri: async (altro = {}) => {
      await p.dimentica('caricato');
      await p.manda({ tipo: 'apri', versioni: [V1], permesso: 'usa', tema: 'chiaro', ...altro });
      await p.attendi('caricato');
      await pausa(800);
    },
    premi: async (testo) => {
      const b = await cornice.waitForFunction((t) => [...document.querySelectorAll('button')].filter((y) => y.offsetParent && !y.disabled)
        .find((y) => y.innerText.trim() === t || y.getAttribute('aria-label') === t), { timeout: 10_000 }, testo);
      await b.evaluate((e) => e.scrollIntoView({ block: 'center' }));
      await b.click();
      await pausa(300);
    },
    accendi: async (titolo) => {
      const i = await cornice.waitForFunction((t) => [...document.querySelectorAll('.interruttore')].find((y) => y.innerText.trim() === t)?.querySelector('input'), {}, titolo);
      await i.evaluate((e) => e.scrollIntoView({ block: 'center' }));
      await i.click();
      await pausa(900);
    },
    scegli: (nome, valore) => cornice.evaluate(([n, v]) => {
      const s = document.querySelector(`select[aria-label="${n}"]`);
      s.value = v;
      s.dispatchEvent(new Event('change'));
    }, [nome, valore]).then(() => pausa(500)),
    testo: () => cornice.$eval('.pannello-corpo', (e) => e.innerText),
    vista: async () => { await p.dimentica('stato'); await p.manda({ tipo: 'stato?' }); return (await p.attendi('stato')).dati; },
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
    /** Quanti pixel di un colore (con tolleranza) si vedono nel modello. */
    pixel: async ([r, v, b]) => {
      await p.dimentica('viewpoint');
      await p.manda({ tipo: 'viewpoint?' });
      const { immagine } = await p.attendi('viewpoint');
      return pagina.evaluate(async (u, c) => {
        const i = new Image(); i.src = u; await i.decode();
        const t = new OffscreenCanvas(i.width, i.height); const g = t.getContext('2d'); g.drawImage(i, 0, 0);
        const d = g.getImageData(0, 0, i.width, i.height).data;
        let n = 0;
        for (let k = 0; k < d.length; k += 4) if (Math.abs(d[k] - c[0]) + Math.abs(d[k + 1] - c[1]) + Math.abs(d[k + 2] - c[2]) < 60) n++;
        return n;
      }, immagine, [r, v, b]);
    },
  };
  return x;
}
const ROSSO = [255, 0, 0];

await prova('accende la pianta sotto il modello: layer, colore, trasparenza, scritte, spegne', async (p) => {
  await p.apri();
  assert.equal(S.stato.richieste.filter((r) => r.includes('/piante')).length, 0, 'finché non si apre il pannello non si chiede niente');
  await apriVoce(p.cornice, 'DXF sotto il modello');
  await pausa(500);
  assert.match(await p.testo(), /In lettura/);
  assert.equal((await p.vista()).piante, undefined);
  assert.equal(await p.pixel(ROSSO), 0);
  await p.accendi('Pianta giusta');
  await p.scatta('piante_01_sotto_il_modello');
  const accesa = await p.pixel(ROSSO);
  assert.ok(accesa > 50, `gli assi rossi si vedono: ${accesa}`);
  assert.deepEqual((await p.vista()).piante, [GIUSTA.id]);
  // il rettangolo dei muri sta sotto i muri del modello: davanti a tutto si vede di più
  await p.accendi('Mostra anche dietro al modello');
  assert.ok(await p.pixel(ROSSO) > accesa, 'davanti si vedono anche le linee coperte');
  await p.accendi('Scritte (1)');
  await p.scatta('piante_02_davanti_con_scritte');
  assert.ok(await p.pixel([0, 0, 255]) > 30, 'la scritta blu');
  await p.cornice.$eval('[data-pianta] details summary', (e) => e.click());
  await p.accendi('ASSI');
  assert.equal(await p.pixel(ROSSO), 0, 'layer spento');
  await p.scegli('Colore del disegno', 'uno');
  assert.ok(await p.pixel([0xd3, 0x2f, 0x2f]) > 30, 'un colore solo');
  await p.premi('Salva per tutti');
  const [metodo, , v] = salvati.at(-1);
  assert.equal(metodo, 'PATCH');
  assert.deepEqual([v.aspetto.colore, v.aspetto.davanti, v.aspetto.testi, v.aspetto.layer_spenti], ['#d32f2f', true, true, ['ASSI']]);
  await p.accendi('Pianta giusta');
  assert.deepEqual((await p.vista()).piante, []);
});

await prova('quota dal piano del modello, unità di misura, 409', async (p) => {
  await p.apri();
  await p.manda({ tipo: 'piante', piante: [STORTA.id] });
  await p.cornice.waitForSelector(`[data-pianta="${STORTA.id}"] select`);
  await pausa(500);
  const sopra = piani.filter((x) => x.quota != null).sort((a, b) => a.quota - b.quota).at(-1);
  const posto = await p.cornice.$$eval('select[aria-label="Piano del modello"] option', (o, n) => o.find((y) => y.textContent.startsWith(n)).value, sopra.nome);
  await p.scegli('Piano del modello', posto);
  assert.match(await p.testo(), new RegExp(`quota ${sopra.quota.toFixed(2).replace('.', ',')} m`));
  await p.scegli('Unità di misura del disegno', 'cm');
  assert.match(await p.testo(), /Nel file: millimetri\. Il disegno è largo \d{3},/);
  await p.scegli('Unità di misura del disegno', 'mm');
  await p.premi('Salva per tutti');
  assert.deepEqual([salvati.at(-1)[2].quota, salvati.at(-1)[2].piano], [sopra.quota, sopra.nome]);
  STORTA.revisione++; // un altro utente
  await p.scegli('Colore del disegno', 'uno');
  p.guasto = true;
  await p.premi('Salva per tutti');
  assert.match(await p.cornice.$eval('.avvisi', (e) => e.innerText), /altro utente/);
  Object.assign(STORTA, { quota: 0, piano: null, aspetto: null });
});

/** Tocca due spigoli del disegno e gli stessi del modello. */
async function dueSpigoli(p, r) {
  await p.manda({ tipo: 'piante', piante: [r.id] });
  await p.cornice.waitForSelector(`[data-pianta="${r.id}"] select`);
  await pausa(1500); // la camera arriva sul disegno
  await p.premi('Posiziona con due punti');
  const j = disegni.get(r.id);
  const t = JSON.parse(j.subarray(12, 12 + j.readUInt32LE(8)));
  const l = t.layer.find((y) => y.nome === 'MURI');
  const da = 12 + j.readUInt32LE(8) + ((4 - (j.readUInt32LE(8) % 4)) % 4) + l.da_punto * 8;
  const vertice = (n) => [j.readFloatLE(da + n * 8) + t.origine[0], j.readFloatLE(da + n * 8 + 4) + t.origine[1]];
  for (const n of [0, 2]) {
    const [x, y] = applica(null, vertice(n), 0.001);
    await p.pagina.mouse.click(...await p.proietta([x, y, r.quota]));
    await pausa(500);
  }
  assert.match(await p.testo(), /Tocca il primo punto sul modello/);
  await p.scatta(`piante_03_punti_${r.titolo.replaceAll(' ', '_')}`);
  await p.manda({ tipo: 'vista', dati: vistaDallAlto });
  await pausa(1500);
  for (const q of [[ingombro[0], ingombro[1]], [ingombro[3], ingombro[4]]]) {
    await p.pagina.mouse.click(...await p.proietta([...q, ingombro[5]]));
    await pausa(1200);
  }
}
let vistaDallAlto;
await prova('due punti: la pianta storta va sul modello', async (p) => {
  await p.apri();
  const c = [(ingombro[0] + ingombro[3]) / 2, (ingombro[1] + ingombro[4]) / 2];
  const base = await p.vista();
  vistaDallAlto = { ...base, camera: { proiezione: 'prospettica', posizione: [c[0], c[1] - 0.5, ingombro[5] + 60], bersaglio: [c[0], c[1], ingombro[5]], zoom: 1 } };
  await dueSpigoli(p, STORTA);
  await p.scatta('piante_04_posizionata');
  await p.premi('Salva la posizione');
  const [metodo, cosa, v] = salvati.at(-1);
  assert.deepEqual([metodo, cosa, v.modo], ['PUT', 'posizione', 'punti']);
  const a = STORTA.posizione;
  assert.ok(Math.abs(a.rotazione + 25) < 0.3, `rotazione ${a.rotazione}`);
  assert.ok(Math.abs(a.scala - 1) < 0.01, `scala ${a.scala}`);
  assert.match(await p.testo(), /Con due punti: girata di -2[45]/);
  await p.premi('Coordinate del file');
  assert.equal(STORTA.posizione, null);
});

await prova('la scala diversa da 1 si segnala e si può rifiutare; Annulla riporta indietro', async (p) => {
  await p.apri();
  await dueSpigoli(p, GRANDE);
  assert.match(await p.testo(), /scala 0,9\d*/);
  await p.accendi('Tieni le misure del disegno (scala 1)');
  await p.premi('Salva la posizione');
  assert.equal(salvati.at(-1)[2].tieni_scala, true);
  assert.equal(GRANDE.posizione.scala, 1);
});

await prova('tema scuro e vista salvata con le piante', async (p) => {
  await p.apri({ tema: 'scuro' });
  const v = await p.vista();
  // la camera della vista resta la sua anche se la pianta finisce di caricarsi dopo
  const camera = { ...v.camera, posizione: v.camera.posizione.map((x) => x * 1.7) };
  await p.manda({ tipo: 'vista', dati: { ...v, camera, piante: [GIUSTA.id] } });
  await pausa(2500);
  const dopo = await p.vista();
  assert.deepEqual(dopo.piante, [GIUSTA.id]);
  dopo.camera.posizione.forEach((x, i) => assert.ok(Math.abs(x - camera.posizione[i]) < 0.05, `${dopo.camera.posizione} ≠ ${camera.posizione}`));
  await p.scatta('piante_05_scuro');
});

await prova('Esplora: «Correggi in Excel» manda all\'app la ricerca, solo a chi può scrivere', async (p) => {
  await p.apri({ modo: 'esplora' });
  await p.premi('Cerca');
  await pausa(800);
  await p.premi('Correggi in Excel');
  const { ricerca } = await p.attendi('correggi');
  assert.deepEqual([ricerca.versioni, ricerca.modo, ricerca.totale > 0], [[V1.id], 'tutti', true]);
  await p.apri({ modo: 'esplora', permesso: 'mostra' });
  await p.premi('Cerca');
  await pausa(800);
  assert.ok(!(await p.cornice.$$eval('button', (b) => b.map((x) => x.innerText))).includes('Correggi in Excel'));
});

await browser.close();
S.chiudi?.();
fs.rmSync(cartella, { recursive: true, force: true });
console.log(`${riuscite} riuscite, ${fallite.length} fallite`);
process.exit(fallite.length ? 1 : 0);
