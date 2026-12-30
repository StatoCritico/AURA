// Allineamento delle nuvole di punti nel visualizzatore: stesse formule e stessi numeri di common/tests/test_bim_nuvole.py.
import assert from 'node:assert/strict';
import test from 'node:test';
import { allinea, applica } from '../src/web/dati/allinea.ts';

const vero = { modo: 'mano', rotazione: 33, perno: [10, 20, 0], traslazione: [706000, 4923000, 12] };
const punti = [[1, 2, 0], [9, 2.5, 0.1], [4, 7, 3]];

test('due o tre coppie ritrovano rotazione e traslazione', () => {
  const coppie = punti.map((p) => ({ nuvola: p, modello: applica(vero, p) }));
  for (const n of [2, 3]) {
    const a = allinea(coppie.slice(0, n));
    assert.ok(Math.abs(a.rotazione - 33) < 1e-6);
    assert.ok(a.errore_mm < 0.1);
    const [p, q] = [applica(a, [100, -50, 2]), applica(vero, [100, -50, 2])];
    assert.ok(Math.hypot(...p.map((v, k) => v - q[k])) < 1e-4);
  }
  assert.equal(applica(null, punti[1])[1], 2.5);
});

test('un punto preso male si vede negli scarti, i punti sovrapposti non bastano', () => {
  const coppie = [[0, 0, 0], [6, 0, 0], [0, 4, 3]].map((p) => ({ nuvola: p, modello: [p[0] + 10, p[1], p[2] + 1] }));
  coppie[2].modello[2] += 0.012;
  const a = allinea(coppie);
  assert.deepEqual(a.scarti_mm.map((s) => Math.round(s * 10) / 10), [4, 4, 8]);
  assert.equal(Math.round(a.errore_mm * 10) / 10, 5.7);
  assert.equal(allinea(coppie.slice(0, 1)), null);
  assert.equal(allinea([{ nuvola: [0, 0, 0], modello: [0, 0, 0] }, { nuvola: [0, 0, 3], modello: [0, 0, 3] }]), null);
});
