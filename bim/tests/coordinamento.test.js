// Interferenze su elementi già scelti, sole coppie, soli elementi cambiati; confronto che vede spostamenti e rotazioni.
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { eseguiClash, leggiSelezione } from '../src/server/clash.js';
import { confronta } from '../src/server/confronto.js';
import { misuraGeometria } from '../src/server/indice.js';
import { creaServizio, leggiConfigurazione } from '../src/server/servizio.js';
import { apri, perNome } from './aiuti.js';

const nomi = (r) => r.esiti.map((e) => [e.a.nome, e.b.nome].sort().join(' | ')).sort();
let server; let base;
before(async () => {
  server = creaServizio({ ...leggiConfigurazione({}), chiave: 'k', porta: 0, registra: () => {} });
  await new Promise((r) => { server.listen(0, '127.0.0.1', r); });
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => server.close());

test('elementi scelti per id: valgono al posto dei filtri, locali compresi', async () => {
  const { modello, indice } = await apri('clash');
  const id = (n) => perNome(indice, n).id;
  const tutti = indice.elementi.map((e) => e.id);
  const r = eseguiClash([modello], { tipo: 'rigido' }, { a: [[id('Trave X')]], b: [tutti] });
  assert.deepEqual(nomi(r), ['Trave X | Trave Y']);
  assert.equal(r.riepilogo.elementi_a, 1);
  assert.equal(r.esiti[0].a.piano, indice.piani.find((p) => p.id === perNome(indice, 'Trave X').piano)?.nome ?? null);
  const locale = indice.elementi.find((e) => e.classe === 'IfcSpace').id;
  assert.equal(eseguiClash([modello], {}, { a: [[locale]], b: [tutti] }).riepilogo.elementi_a, 1);
  // un gruppo con sé stesso: ogni coppia una volta sola
  assert.deepEqual(nomi(eseguiClash([modello], {}, { a: [[id('Trave X'), id('Trave Y')]] })), ['Trave X | Trave Y']);
  assert.match(eseguiClash([modello], {}, { a: [[]], b: [tutti] }).riepilogo.avvisi[0], /gruppo A/);
});

test('solo ciò che è cambiato: basta uno dei due', async () => {
  const [a, b] = [await apri('clash'), await apri('impianto')];
  const par = { gruppi: { a: { modelli: [0] }, b: { modelli: [1] } } };
  const trave = perNome(a.indice, 'Trave X').id; const tubo = perNome(b.indice, 'Tubo').id;
  const n = (cambiati) => eseguiClash([a.modello, b.modello], par, { cambiati });
  assert.equal(n([[trave], null]).esiti.length, 1);
  assert.equal(n([null, [tubo]]).esiti.length, 1);
  const altro = n([[perNome(a.indice, 'Blocco').id], null]);
  assert.deepEqual([altro.esiti.length, altro.riepilogo.elementi_cambiati], [0, 1]);
  const niente = n([null, []]);
  assert.equal(niente.riepilogo.coppie_candidate, 0);
  assert.match(niente.riepilogo.avvisi[0], /Nessun elemento/);
});

test('ricontrollo: solo le coppie chieste, ognuna con il suo numero', async () => {
  const { modello, indice } = await apri('clash');
  const id = (n) => perNome(indice, n).id;
  const coppie = [[0, id('Trave Y'), 0, id('Trave X')], [0, id('Blocco'), 0, id('Trave X')], [0, id('Trave X'), 0, id('Trave Y')]];
  const r = eseguiClash([modello], {}, { a: [[...new Set(coppie.map((c) => c[1]))]], b: [[...new Set(coppie.map((c) => c[3]))]], coppie });
  assert.deepEqual(r.esiti.map((e) => e.coppia).sort(), [0, 2]);
  assert.ok(Math.abs(r.esiti[0].distanza_mm + 300) < 0.5);
});

test('selezione sbagliata: 400', () => {
  for (const s of [[], { a: [[1]] }, { a: ['x', null] }, { a: [[1.5], null] }, { coppie: [[0, 1, 2, 3]] }, { coppie: [[0, 1]] }]) {
    assert.throws(() => leggiSelezione(s, 2), (e) => e.codice === 400, JSON.stringify(s));
  }
  assert.equal(leggiSelezione(null, 2), null);
});

test('via HTTP: 300.000 id (oltre il limite di 1 MB dei campi)', async () => {
  const { frag, indice } = await apri('clash');
  const manda = async (elementi) => {
    const f = new FormData();
    f.set('m0', new Blob([frag]));
    f.set('elementi', new Blob([elementi]));
    f.set('parametri', '{}');
    const r = await fetch(`${base}/api/clash`, { method: 'POST', body: f, headers: { 'X-API-Key': 'k' } });
    return [r.status, await r.json()];
  };
  const tanti = JSON.stringify({ a: [[...indice.elementi.map((e) => e.id), ...Array.from({ length: 300_000 }, (_, i) => 1e6 + i)]] });
  assert.ok(tanti.length > 2 * 1024 * 1024);
  const [stato, r] = await manda(tanti);
  assert.equal(stato, 200, JSON.stringify(r).slice(0, 300));
  // tutti gli elementi, locali compresi: chi sceglie per id li ha già tolti se non li vuole
  assert.ok(r.esiti.length >= 5);
  assert.equal((await manda('{'))[0], 400);
  assert.equal((await manda('{"a":[]}'))[0], 400);
});

// una controventatura: parallelepipedo sottile da un angolo all'altro del riquadro
function asta(salita, spostata = 0) {
  const p = []; const [l, h, s] = [4, 3, 0.1];
  for (const y of [0, s]) for (const [x, z] of [[0, 0], [s, 0], [l, h], [l - s, h]]) p.push((salita ? x : l - x) + spostata, y, z);
  const facce = [[0, 1, 2, 3], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]];
  return [{ posizioni: Float64Array.from(p), indici: facce.flatMap(([a, b, c, d]) => [a, b, c, a, c, d]) }];
}

test('confronto: spostamenti, cambi di forma e rotazioni dentro lo stesso ingombro', () => {
  const elemento = (parti, resto = {}) => {
    const g = misuraGeometria(parti, { forma: true });
    return { id: 1, guid: 'g', classe: 'IfcMember', nome: 'Asta', box: g.box, geometria: { area: g.area, volume: g.volume, triangoli: g.triangoli, centro: g.centro, momenti: g.momenti }, ...resto };
  };
  const campi = (x, y) => {
    const r = confronta({ elementi: [x] }, { elementi: [y] });
    return r.modificati.flatMap((m) => m.modifiche.map((c) => c.campo));
  };
  const su = elemento(asta(true)); const giu = elemento(asta(false));
  assert.deepEqual(su.box, giu.box);
  assert.ok(Math.abs(su.geometria.volume - giu.geometria.volume) < 1e-9);
  assert.deepEqual(campi(su, su), []);
  assert.deepEqual(campi(su, giu), ['geometria.disposizione']);
  assert.deepEqual(campi(su, elemento(asta(true, 0.05))), ['box']);
  assert.deepEqual(campi(su, elemento(asta(true, 0.0005))), [], 'mezzo millimetro è rumore');
  // la stessa forma divisa in altri triangoli non è cambiata
  const [{ posizioni, indici }] = asta(true);
  const altri = [];
  for (let i = 0; i < indici.length; i += 6) altri.push(indici[i + 1], indici[i + 2], indici[i + 5], indici[i + 1], indici[i + 5], indici[i]);
  assert.deepEqual(campi(su, elemento([{ posizioni, indici: altri }])), []);
  // indici convertiti prima di questa versione: si dice che cosa non si vede
  const vecchio = structuredClone(su); delete vecchio.geometria.momenti; delete vecchio.geometria.centro;
  const r = confronta({ elementi: [vecchio] }, { elementi: [giu] });
  assert.equal(r.modificati.length, 0);
  assert.match(r.riepilogo.avvisi[0], /prima: indice.*Riconverti/s);
});

test('gli indici veri hanno la disposizione e lo stesso modello non risulta cambiato', async () => {
  const [a, b] = [(await apri('dati')).indice, (await apri('dati_v2')).indice];
  assert.equal(a.elementi.find((e) => e.geometria).geometria.momenti.length, 6);
  assert.equal(confronta(a, structuredClone(a)).modificati.length, 0);
  assert.deepEqual(confronta(a, b).riepilogo.avvisi, []);
});
