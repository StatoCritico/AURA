import assert from 'node:assert/strict';
import { test } from 'node:test';
import { confronta } from '../src/server/confronto.js';
import { apri } from './aiuti.js';

test('confronto fra due versioni', async () => {
  const [a, b] = [(await apri('dati')).indice, (await apri('dati_v2')).indice];
  const r = confronta(a, b);
  assert.deepEqual(r.aggiunti.map((e) => [e.nome, e.piano]), [['Tavolo', 'Piano primo']]);
  assert.deepEqual(r.tolti.map((e) => e.nome), ['Armadio']);
  assert.deepEqual(r.modificati.map((e) => e.nome), ['Muro 1']);
  const m = Object.fromEntries(r.modificati[0].modifiche.map((x) => [x.campo, [x.prima, x.dopo]]));
  assert.deepEqual(m['pset.Pset_WallCommon.FireRating'], ['REI 120', 'REI 60']);
  assert.deepEqual(m.box, [[1, 2, 3.5, 6, 2.3, 6.5], [1, 2, 3.5, 6, 2.35, 6.5]]);
  assert.deepEqual(Object.keys(m).sort(), ['box', 'geometria.area', 'geometria.volume', 'pset.Pset_WallCommon.FireRating']);
  assert.equal(r.riepilogo.invariati, 1);
});

test('stesso modello: nessuna differenza, anche con id e ordine diversi', async () => {
  const { indice } = await apri('dati');
  const altro = structuredClone(indice);
  altro.piani.forEach((p) => { p.id += 1000; });
  altro.elementi.forEach((e) => { e.id += 1000; if (e.piano) e.piano += 1000; });
  altro.elementi.reverse();
  const r = confronta(indice, altro);
  assert.deepEqual([r.riepilogo.aggiunti, r.riepilogo.tolti, r.riepilogo.modificati, r.riepilogo.invariati], [0, 0, 0, 3]);
  assert.throws(() => confronta({}, indice), (e) => e.codice === 422);
});
