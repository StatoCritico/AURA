import assert from 'node:assert/strict';
import { test } from 'node:test';
import { web } from './ts.js';

const M = await web('dati/foglio_modifica');
const G = await web('dati/foglio_geometria');
const R = await web('dati/ritaglio');
const { Salvataggio } = await web('dati/salvataggio');

const vicino = (a, b, e = 1e-6) => a.forEach((x, i) => assert.ok(Math.abs(x - b[i]) <= e, `${a} ≠ ${b}`));
const fin = (id, x, y, altro = {}) => M.finestraNuova({ tipo: 'prospetto', lato: 'fronte' }, ['v'], { x, y, larga: 100, alta: 50 }, { id, ...altro });
const foglio = (...z) => M.aggiungiFinestra(M.foglioNuovo(), ...z);

test('formati: A4…A0 nei due versi, lungo e libero', () => {
  assert.deepEqual([M.carta('A4', false).larga, M.carta('A4', false).alta], [210, 297]);
  assert.deepEqual([M.carta('A0').larga, M.carta('A0').alta], [1189, 841]);
  const l = M.carta('lungo');
  assert.deepEqual([l.nome, l.larga, l.alta], ['lungo', 840, 297]);
  assert.deepEqual([M.carta('lungo', true, l, { larga: 99999, alta: 297 }).larga], [5000]);
  const m = { ...M.carta('A3'), margini: { sinistra: 30, destra: 5, alto: 5, basso: 5 } };
  assert.deepEqual(M.carta('A1', true, m).margini, m.margini);
});

test('dal disegno al foglio e ritorno: scala, centro e giro', () => {
  const f = fin('a', 10, 20, { scala: 50, centro: [3, 4] });
  const t = G.trasformaFinestra(f);
  vicino(t.mm([3, 4]), [60, 45]);
  vicino(t.mm([4, 4]), [80, 45]); // 1 m a 1:50 = 20 mm
  const g = G.trasformaFinestra({ ...f, ruota: 90 });
  vicino(g.mm([4, 4]), [60, 25]); // un quarto di giro antiorario: ciò che era a destra va in alto
  vicino(g.metri(g.mm([7.5, -2])), [7.5, -2]);
  vicino(G.trasformaFinestra({ ...f, centro: null }, { riquadro: [0, 0, 12, 8] }).mm([6, 4]), [60, 45]);
});

test('modifiche pure: sposta, tira, ordina, togli non toccano il foglio di partenza', () => {
  const a = foglio(fin('a', 10, 10), fin('b', 200, 10));
  const prima = JSON.stringify(a);
  const f = M.aggiungiAnnotazione(a, { id: 's', tipo: 'scala_grafica', x: 0, y: 0, finestra: 'a' }, { id: 'l', tipo: 'linea', punti: [[0, 0], [5, 5]] });
  assert.deepEqual(M.sposta(f, new Set(['l', 'a']), 2, 3).annotazioni[1].punti, [[2, 3], [7, 8]]);
  assert.deepEqual(M.ordina(f, 'a', 'primo').finestre.map((z) => z.id), ['b', 'a']);
  assert.deepEqual(M.ordina(f, 'a', 'indietro').finestre.map((z) => z.id), ['a', 'b']);
  const t = M.togli(f, new Set(['a']));
  assert.deepEqual([t.finestre.map((z) => z.id), t.annotazioni.map((z) => z.id)], [['b'], ['l']]);
  assert.equal(JSON.stringify(a), prima);
  const r = { x: 10, y: 10, larga: 100, alta: 50 };
  assert.deepEqual(M.tira(r, 'no', 20, 10), { x: 30, y: 20, larga: 80, alta: 40 });
  assert.deepEqual(M.tira(r, 'e', -500, 0), { x: 10, y: 10, larga: 10, alta: 50 });
  assert.deepEqual(M.tira(r, 'se', 100, 0, 10, true), { x: 10, y: 10, larga: 200, alta: 100 });
});

test('copia e incolla fra tavole: id nuovi, la scala grafica segue la finestra copiata', () => {
  const f = M.aggiungiAnnotazione(foglio(fin('a', 10, 10, { quote: [{ id: 'q', a: [0, 0], b: [1, 0], distanza: 1 }] })),
    { id: 's', tipo: 'scala_grafica', x: 0, y: 0, finestra: 'a' }, { id: 'p', tipo: 'segnalazione', x: 1, y: 1, segnalazione: 'x', numero: 3 });
  const a = M.leggiAppunti(JSON.stringify(M.copia(f, new Set(['a', 's', 'p']))));
  assert.equal(a.annotazioni.length, 1, 'una segnalazione non si copia');
  const { foglio: altro, ids } = M.incolla(M.foglioNuovo(), a, 0, 0);
  assert.equal(ids.size, 2);
  assert.notEqual(altro.finestre[0].id, 'a');
  assert.notEqual(altro.finestre[0].quote[0].id, 'q');
  assert.equal(altro.annotazioni[0].finestra, altro.finestre[0].id);
  assert.equal(M.leggiAppunti('{"tipo":"altro"}'), null);
  assert.equal(M.leggiAppunti('testo'), null);
});

test('agganci: bordi e mezzerie vincono sulla griglia; fuori soglia niente', () => {
  const f = foglio(fin('a', 40, 30));
  const linee = M.lineeAggancio(f, new Set());
  const r = { x: 41.2, y: 100, larga: 60, alta: 20 };
  const a = M.aggancia(r, linee, { griglia: 5, oggetti: true }, 2);
  assert.ok(Math.abs(a.dx + 1.2) < 1e-9);
  assert.deepEqual(a.guide, [{ asse: 'x', valore: 40 }]);
  assert.equal(M.aggancia({ ...r, y: 101 }, linee, { griglia: 5, oggetti: false }, 2).dy, -1);
  assert.deepEqual(M.aggancia({ ...r, x: 55 }, linee, { griglia: null, oggetti: false }, 2), { dx: 0, dy: 0, guide: [] });
});

test('posto libero: non copre finestre né cartiglio; scala che ci sta', () => {
  const f = foglio(fin('a', 25, 15));
  const c = { larga: 180, alta: 60 };
  const p = M.postoLibero(f, 100, 60, c);
  assert.ok(!M.siToccano(p, { x: 25, y: 15, larga: 100, alta: 50 }));
  assert.equal(M.postoLibero(f, 380, 270, c), null);
  assert.ok(M.postoComunque(f, 380, 270, c).x > 0);
  assert.equal(M.scalaAdatta([0, 0, 12, 8], 260, 200), 50);
  assert.equal(M.scalaAdatta([0, 0, 90_000, 8], 260, 200), 354_000);
});

test('che cosa si tocca: le nuvole solo sul bordo, sopra vince l\'ultima', () => {
  const f = M.aggiungiAnnotazione(foglio(fin('a', 10, 10), fin('b', 60, 10)), { id: 'n', tipo: 'nuvola', x: 20, y: 20, larga: 30, alta: 20 });
  assert.equal(M.trova(f, [35, 30], 1), 'a');
  assert.equal(M.trova(f, [20, 30], 1), 'n');
  assert.equal(M.trova(f, [80, 30], 1), 'b');
  assert.equal(M.trova(f, [300, 200], 1), null);
});

test('storia: annulla e ripeti senza limite, un trascinamento è un passo solo', () => {
  const s = new M.Storia(foglio(fin('a', 0, 0)));
  const x = () => s.foglio.finestre[0].x;
  for (let i = 1; i <= 5; i++) s.applica(M.conFinestra(s.foglio, 'a', { x: i }), 'sposta');
  s.chiudi();
  s.applica(M.conFinestra(s.foglio, 'a', { x: 50 }), 'sposta');
  assert.equal(x(), 50);
  s.annulla();
  assert.equal(x(), 5);
  s.annulla();
  assert.equal(x(), 0);
  assert.equal(s.annulla(), false);
  s.ripeti();
  s.ripeti();
  assert.equal(x(), 50);
  s.annulla();
  s.applica(M.conFinestra(s.foglio, 'a', { x: 9 }));
  assert.equal(s.ripetibile, false);
  for (let i = 0; i < 3000; i++) s.applica(M.conFinestra(s.foglio, 'a', { x: i + 100 }));
  for (let i = 0; i < 3001; i++) assert.ok(s.annulla());
  assert.equal(x(), 5);
});

test('un foglio vecchio o incompleto si apre, uno di un formato nuovo no', () => {
  const f = M.leggiFoglio({ formato: 1, finestre: [{ id: 'a', x: 1, y: 2, larga: 3, alta: 4, scala: 20 }] });
  assert.equal(f.finestre[0].id, 'a');
  assert.deepEqual(f.finestre[0].quote, []);
  assert.equal(f.penne.sezione.spessore, 0.4);
  assert.equal(M.leggiFoglio({ formato: 2 }), null);
  assert.equal(M.leggiFoglio(null), null);
});

test('taglio dei triangoli: area giusta e stesso punto nuovo per due triangoli vicini', () => {
  const area = (t) => { let s = 0; for (let i = 0; i < t.length; i += 9) s += Math.abs((t[i + 3] - t[i]) * (t[i + 7] - t[i + 1]) - (t[i + 6] - t[i]) * (t[i + 4] - t[i + 1])) / 2; return s; };
  const q = [0, 0, 0, 3, 0, 0, 3, 7, 0, 0, 0, 0, 3, 7, 0, 0, 7, 0];
  const r = R.tagliaTriangoli(q, { n: [0, -1, 0], c: 2.3 });
  assert.ok(Math.abs(area(r) - 3 * 2.3) < 1e-9);
  const sul = new Set();
  for (let i = 0; i < r.length; i += 3) if (Math.abs(r[i + 1] - 2.3) < 1e-9) sul.add(`${r[i]},${r[i + 1]}`);
  assert.equal(sul.size, 3); // due sui lati e uno solo sulla diagonale in comune
  assert.equal(R.tagliaTriangoli(q, { n: [0, 1, 0], c: 1 }).length, 18);
  assert.equal(R.tagliaTriangoli(q, { n: [0, -1, 0], c: -1 }).length, 0);
});

test('segmenti: doppioni tolti, fascia di quota rispettata', () => {
  assert.equal(R.senzaDoppioni([0, 0, 1, 0, 1, 0, 0, 0, 0, 0, 0, 0.00001]).length, 4);
  vicino([...R.fasciaY(new Float32Array([0, 0, 10, 10, 0, 20, 1, 20]), 2, 5)], [2, 2, 5, 5], 1e-6);
  assert.deepEqual(R.riquadroDi(new Float32Array([1, 2, 3, -4])), [1, -4, 3, 2]);
  assert.equal(R.riquadroDi(new Float32Array()), null);
});

test('salvataggio: un invio per volta, il 409 ferma tutto, l\'errore si può riprovare', async () => {
  const stati = [];
  const inviati = [];
  let esito = () => ({ aggiornato_il: String(inviati.length + 1) });
  const f0 = M.foglioNuovo();
  const s = new Salvataggio({ id: 't', numero: '1', titolo: 'T', aggiornato_il: '1' }, f0, async (d) => {
    inviati.push(d);
    await new Promise((r) => { setTimeout(r, 5); });
    return esito();
  }, (x) => stati.push(x.fase), 5);
  const f1 = M.conFinestra(M.aggiungiFinestra(f0, fin('a', 0, 0)), 'a', { x: 1 });
  s.segna({ foglio: f1 });
  assert.ok(s.daSalvare);
  const p = s.salva();
  const f2 = M.conFinestra(f1, 'a', { x: 2 });
  s.segna({ foglio: f2 }); // mentre salva
  await p;
  await s.salva();
  assert.deepEqual(inviati.map((x) => [x.foglio.finestre[0].x, x.aggiornato_il]), [[1, '1'], [2, '2']]);
  assert.equal(s.daSalvare, false);
  esito = () => { throw new Error('rete'); };
  s.segna({ titolo: 'Nuovo' });
  assert.equal(await s.salva(), false);
  assert.equal(s.stato.motivo, 'rete');
  esito = () => { throw Object.assign(new Error('x'), { stato: 409 }); };
  assert.equal(await s.salva(), false);
  assert.equal(s.stato.fase, 'conflitto');
  const n = inviati.length;
  s.segna({ titolo: 'Altro' });
  assert.equal(await s.salva(), false);
  assert.equal(inviati.length, n, 'dopo un conflitto non si manda più niente');
  assert.ok(stati.includes('salvo') && stati.includes('salvata') && stati.includes('errore'));
});
