// Fogli dello spazio carta: disegno, PDF vettoriale, impaginazione automatica. Niente browser: il modulo si impacchetta con vite.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import fs from 'node:fs';
import { before, test } from 'node:test';
import { inflateSync } from 'node:zlib';
import { carica, CARATTERI, finestra, foglio, fogliCompleto, MISURE, pianta, PNG, VALORI } from './fogli_finti.js';

let M;
before(async () => { M = await carica(); });
const PT = 72 / 25.4;
const contorno = (altro = {}) => ({ cartiglio: null, valori: VALORI, revisioni: [], ...altro });
const uno = (f, d = pianta(), c = contorno()) => ({ foglio: f, disegni: new Map([['f1', d]]), contorno: c });

/** Oggetti, pagine e contenuti di un PDF scritto da noi. */
function leggi(b) {
  const t = Buffer.from(b).toString('latin1');
  const oggetti = new Map([...t.matchAll(/\n(\d+) 0 obj\n([\s\S]*?)\nendobj(?=\n)/g)].map((m) => [Number(m[1]), m[2]]));
  const flusso = (n) => { const o = oggetti.get(n); return inflateSync(Buffer.from(o.slice(o.indexOf('stream\n') + 7, o.lastIndexOf('\nendstream')), 'latin1')).toString('latin1'); };
  const pagine = [...oggetti.values()].filter((o) => o.includes('/Type /Page ')).map((o) => ({
    misure: o.match(/MediaBox \[0 0 ([\d.]+) ([\d.]+)\]/).slice(1).map((x) => Number(x) / PT), testo: flusso(Number(o.match(/Contents (\d+)/)[1])), voce: o }));
  return { t, oggetti, pagine };
}
/** Segmenti in mm (y dal basso) con lo spessore della penna in mm. */
function segmenti(testo) {
  const r = [];
  let penna = 0, qui = null;
  for (const riga of testo.split('\n')) {
    let m;
    if ((m = /^([\d.]+) w$/.exec(riga))) penna = Number(m[1]) / PT;
    else for (const x of riga.matchAll(/(-?[\d.]+) (-?[\d.]+) (m|l)\b/g)) {
      const p = [Number(x[1]) / PT, Number(x[2]) / PT];
      if (x[3] === 'l' && qui) r.push({ da: qui, a: p, penna });
      qui = p;
    }
  }
  return r;
}
const lungo = (s) => Math.hypot(s.a[0] - s.da[0], s.a[1] - s.da[1]);

test('una lunghezza nota ha la misura giusta sulla carta, a ogni scala e ruotata', async () => {
  for (const [scala, ruota] of [[100, 0], [50, 0], [200, 30], [100, 90]]) {
    const { pagine } = leggi(await M.pdf([uno(foglio('A0', { finestre: [finestra({ larga: 900, alta: 600, scala, ruota })] }))], { caratteri: CARATTERI }));
    const muri = segmenti(pagine[0].testo).filter((s) => Math.abs(s.penna - 0.4) < 0.001).map(lungo);
    const atteso = 20300 / scala; // il lato lungo dell'edificio, 20,30 m
    assert.ok(muri.some((l) => Math.abs(l - atteso) < 0.01), `1:${scala} ruotata di ${ruota}: ${Math.max(...muri)} invece di ${atteso}`);
  }
});

test('formati misti, metadati, segnalibri, caratteri incorporati', async () => {
  const fogli = ['A3', 'A1', 'A4', 'A0'].map((f, i) => uno(foglio(f), pianta(), contorno({ valori: { ...VALORI, numero: `A-10${i}` } })));
  fogli[2].foglio.carta = { ...fogli[2].foglio.carta, larga: 210, alta: 297 }; // in piedi
  const { t, pagine } = leggi(await M.pdf(fogli, { caratteri: CARATTERI, titolo: 'Serie – città' }));
  assert.deepEqual(pagine.map((p) => p.misure.map(Math.round)), [MISURE.A3, MISURE.A1, [210, 297], MISURE.A0]);
  assert.equal((t.match(/\/FontFile2/g) ?? []).length, 2); // una copia sola di ogni carattere
  assert.match(t, /\/PrintScaling \/None/);
  const esa = (s) => [...s].map((c) => c.charCodeAt(0).toString(16).padStart(4, '0')).join('');
  assert.ok(t.includes(`<FEFF${esa('Serie – città')}>`));
  assert.ok(t.includes(`<FEFF${esa('A-103 – Pianta piano terra – così com’è')}>`));
  // la tabella delle posizioni è giusta
  const xref = Number(/startxref\n(\d+)/.exec(t)[1]);
  assert.ok(t.startsWith('xref', xref));
  const posti = t.slice(xref).split('\n').slice(3, -5).filter((r) => / n $/.test(r)).map((r) => Number(r.slice(0, 10)));
  posti.forEach((p, i) => assert.ok(t.startsWith(`${i + 1} 0 obj`, p)));
});

test('tutte le annotazioni, ritaglio, spessori, colori', async () => {
  const c = fogliCompleto();
  const colori = leggi(await M.pdf([c], { caratteri: CARATTERI })).pagine[0];
  assert.match(colori.testo, /re W n/);
  assert.match(colori.testo, /0\.816 0\.196 0\.220 RG/);
  assert.match(colori.testo, /\/Im1 Do/);
  assert.match(colori.voce, /\/XObject << \/Im1/);
  const grigi = leggi(await M.pdf([c], { caratteri: CARATTERI, colori: 'grigi', spessori: 2, senzaSegnalazioni: true })).pagine[0].testo;
  for (const m of grigi.matchAll(/^([\d.]+) ([\d.]+) ([\d.]+) RG$/gm)) assert.ok(m[1] === m[2] && m[2] === m[3], m[0]);
  assert.ok(segmenti(grigi).some((s) => Math.abs(s.penna - 0.8) < 0.001));
  const nero = leggi(await M.pdf([c], { caratteri: CARATTERI, colori: 'nero' })).pagine[0].testo;
  for (const m of nero.matchAll(/^([\d.]+) [\d.]+ [\d.]+ RG$/gm)) assert.ok(['0.000', '1.000'].includes(m[1]), m[0]);
  assert.ok(grigi.length < colori.testo.length * 1.05);
});

test('ridotto a un altro formato: misure in proporzione e scala scritta giusta', async () => {
  const f = uno(foglio('A1', { finestre: [finestra({ larga: 700, alta: 350 })] }));
  const p = leggi(await M.pdf([f], { caratteri: CARATTERI, formato: 'A3' })).pagine[0];
  assert.deepEqual(p.misure.map(Math.round), MISURE.A3);
  const l = segmenti(p.testo).map(lungo);
  assert.ok(l.some((x) => Math.abs(x - 203 * (420 / 841)) < 0.02));
  const r = M.riduzione(f.foglio, 'A3');
  const v = M.valoriCartiglio(f.foglio, f.contorno, { ridotta: { fattore: r.fattore, formato: 'A3' } });
  assert.equal(v.scala, '1:200 ridotta');
  assert.equal(v.formato, 'A3 (da A1)');
  assert.equal(M.riduzione(foglio('A3'), 'A3'), null);
});

test('una finestra senza disegno non si stampa', async () => {
  await assert.rejects(M.pdf([{ foglio: foglio(), disegni: new Map(), contorno: contorno() }], { caratteri: CARATTERI }), /«Pianta Piano terra» non è stato calcolato/);
  await assert.rejects(M.pdf([], { caratteri: CARATTERI }), /Nessuna tavola/);
  const rotta = foglio('A3', { annotazioni: [{ id: 'i', tipo: 'immagine', x: 1, y: 1, larga: 5, alta: 5, dati: `${PNG.slice(0, 90)}AAAA` }] });
  await assert.rejects(M.pdf([uno(rotta)], { caratteri: CARATTERI }), /immagine del foglio/);
});

test('testi: a capo, tagli, campi scritti a mano', () => {
  const r = M.righe('una parola lunghissimaaaaaaaaaaaaaaaaaaaaaaaaaaaaa e basta\nnuova', 2.5, 30);
  assert.ok(r.length > 3 && r.every((x) => M.larghezzaTesto(x, 2.5) <= 30));
  assert.equal(r.at(-1), 'nuova');
  assert.equal(M.valoriCartiglio(foglio('A3', { campi: { titolo: 'A mano', cig: ' ' } }), contorno()).titolo, 'A mano');
  assert.equal(M.valoriCartiglio(foglio('A3', { campi: { cig: ' ' } }), contorno()).cig, VALORI.cig);
  assert.equal(M.tinta('#d03238', 'bn'), '#000000');
  assert.equal(M.tinta('#ffffff', 'bn'), '#ffffff');
});

test('il cartiglio di AURA è lo stesso nel server', () => {
  const qui = new URL('../src/web/dati/cartiglio_aura.json', import.meta.url);
  const la = new URL('../../common/bim/dati/cartiglio_aura.json', import.meta.url);
  if (fs.existsSync(la)) assert.deepEqual(JSON.parse(fs.readFileSync(qui)), JSON.parse(fs.readFileSync(la)));
});

test('sha256 anche senza crypto.subtle', () => {
  for (const n of [0, 1, 55, 56, 63, 64, 65, 1000, 70_001]) {
    const b = Uint8Array.from({ length: n }, (_, i) => (i * 31) & 255);
    assert.equal(Buffer.from(M.calcolata(b)).toString('hex'), createHash('sha256').update(b).digest('hex'), String(n));
  }
});

// ---- impaginazione automatica -------------------------------------------------------------------------
const PIANTA = { tipo: 'pianta', piano: 'Terra', quota: 0, taglio: 1.2, profondita: 1.25 };
const o = (altro) => ({ versioni: ['v'], formato: 'A3', scala: 100, dividi: false, cartiglioDati: null, ...altro });
/** Il disegno sta tutto nel riquadro della finestra, che non tocca il cartiglio. */
function controlla(p, d) {
  const f = p.foglio.finestre[0];
  const c = p.foglio.carta;
  const g = M.ingombroCartiglio(null);
  assert.ok(f.x >= c.margini.sinistra && f.x + f.larga <= c.larga - c.margini.destra && f.y >= c.margini.alto && f.y + f.alta + 9 <= c.alta - c.margini.basso);
  assert.ok(f.x + f.larga <= c.larga - c.margini.destra - g.larga || f.y + f.alta <= c.alta - c.margini.basso - g.alta, 'tocca il cartiglio');
  if (d) {
    const t = M.trasformaFinestra(f, d);
    for (const [x, y] of [[d.riquadro[0], d.riquadro[1]], [d.riquadro[2], d.riquadro[3]]].map((q) => t.mm(q))) {
      assert.ok(x >= f.x - 1e-3 && x <= f.x + f.larga + 1e-3 && y >= f.y - 1e-3 && y <= f.y + f.alta + 1e-3, 'esce dalla finestra');
    }
  }
}
test('formato e scala si adattano', () => {
  const d = pianta(4, 3);
  for (const [formato, scala, atteso] of [['A3', 100, ['A3', 100]], [null, 100, ['A3', 100]], [null, 50, ['A2', 50]], ['A4', null, ['A4', 200]], ['A1', null, ['A1', 50]]]) {
    const r = M.impagina(PIANTA, d, o({ formato, scala }));
    assert.equal(r.pagine?.length, 1, r.problema);
    const f = r.pagine[0].foglio;
    assert.deepEqual([f.carta.nome, f.finestre[0].scala], atteso);
    controlla(r.pagine[0], d);
  }
});
test('se non ci sta lo dice, con che cosa fare', () => {
  const r = M.impagina(PIANTA, pianta(4, 3), o({ scala: 50 }));
  assert.match(r.problema, /a 1:50 occupa 408×248 mm e in A3 ce ne stanno .*il formato A2 oppure la scala 1:100 oppure la divisione/);
});
test('diviso in più fogli: tutto coperto, striscia in comune, quadro d\'unione', () => {
  const d = pianta(12, 6); // 60,3 × 24,3 m
  const r = M.impagina(PIANTA, d, o({ scala: 50, dividi: true, sovrapposizione: 20 }));
  const [quadro, ...parti] = r.pagine;
  assert.match(quadro.titolo, /quadro d'unione/);
  controlla(quadro, d);
  assert.equal(quadro.foglio.annotazioni.filter((a) => a.tipo === 'rettangolo').length, parti.length);
  const viste = parti.map((p) => {
    controlla(p);
    const f = p.foglio.finestre[0];
    const t = M.trasformaFinestra(f, d);
    return [...t.metri([f.x, f.y]), ...t.metri([f.x + f.larga, f.y + f.alta])];
  });
  for (let x = 0; x <= 60.3; x += 0.9) for (let y = 0; y <= 24.3; y += 0.9) {
    assert.ok(viste.some((v) => x >= v[0] - 1e-6 && x <= v[2] + 1e-6 && y >= v[1] - 1e-6 && y <= v[3] + 1e-6), `(${x}, ${y}) non sta in nessun foglio`);
  }
  assert.ok(Math.abs(viste[0][2] - viste[1][0] - 1) < 1e-6, 'la striscia in comune è di 20 mm a 1:50 = 1 m');
  assert.match(parti[0].foglio.annotazioni.find((a) => a.tipo === 'testo').testo, /Continua: a destra parte 2/);
});
test('le parti senza disegno si saltano; troppe parti si rifiutano', () => {
  const s = new Float32Array([0, 0, 2, 2, 98, 48, 100, 50]);
  const d = { sezione: s, proiezione: new Float32Array(), nascoste: new Float32Array(), riquadro: [0, 0, 100, 50] };
  const r = M.impagina(PIANTA, d, o({ scala: 50, dividi: true }));
  assert.equal(r.pagine.length, 3); // il quadro e i due angoli
  assert.match(M.impagina(PIANTA, pianta(100, 50), o({ scala: 10, dividi: true })).problema, /servirebbero \d+ fogli/);
  assert.match(M.impagina(PIANTA, { riquadro: [0, 0, 0, 0] }, o()).problema, /nulla/);
});
test('numeri di seguito', () => {
  assert.deepEqual(['A-101', 'T09', 'Pianta', 'A99'].map(M.numeroDopo), ['A-102', 'T10', 'Pianta 2', 'A100']);
});
