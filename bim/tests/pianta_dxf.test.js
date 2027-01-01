import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';
import { aggancia, applica, coloreVisibile, duePunti, leggiPianta, tratti } from '../src/web/dati/pianta_dxf.ts';

/** Il formato di common/bim/piante.py, scritto a mano: due layer, tre polilinee. */
export function finta({ rovina = (b) => b } = {}) {
  const testata = { origine: [1000, 2000], riquadro: [990, 1990, 1010, 2010], punti: 7, linee: 3, testi: [], layer: [
    { nome: 'MURI è', colore: '#ff0000', spento: false, linee: 2, testi: 0, da_punto: 0, da_linea: 0, punti: 5 },
    { nome: 'ALTRO', colore: '#ffffff', spento: true, linee: 1, testi: 0, da_punto: 5, da_linea: 2, punti: 2 }] };
  const j = Buffer.from(JSON.stringify(testata));
  const lungo = Buffer.alloc(4); lungo.writeUInt32LE(j.length);
  const b = Buffer.concat([Buffer.from('AURAPDX1'), lungo, j, Buffer.alloc((4 - (j.length % 4)) % 4),
    Buffer.from(new Float32Array([-10, -10, 10, -10, 10, 10, 0, 0, 0, 5, 3, 3, 4, 4]).buffer), Buffer.from(new Uint32Array([3, 2, 2]).buffer)]);
  const r = rovina(b);
  return r.buffer.slice(r.byteOffset, r.byteOffset + r.length);
}

test('disegno: testata, tratti, file rovinati', () => {
  const d = leggiPianta(finta());
  assert.equal(d.testata.layer[0].nome, 'MURI è');
  assert.deepEqual([...tratti(d, d.testata.layer[0])], [0, 1, 1, 2, 3, 4]);
  assert.deepEqual([...tratti(d, d.testata.layer[1])], [5, 6]);
  assert.throws(() => leggiPianta(finta({ rovina: (b) => b.subarray(0, b.length - 4) })), /a metà/);
  assert.throws(() => leggiPianta(finta({ rovina: (b) => b.fill(0, 0, 8) })), /non è leggibile/);
  assert.throws(() => leggiPianta(new ArrayBuffer(3)), /non è leggibile/);
});

test('aggancio: vertice, tratto, layer spento, lontano', () => {
  const d = leggiPianta(finta());
  const tutti = () => false;
  assert.deepEqual(aggancia(d, [9.5, -9.6], 1, tutti), [10, -10]);
  assert.deepEqual(aggancia(d, [2, -9.5], 1, tutti), [2, -10]);
  assert.equal(aggancia(d, [3.1, 3.1], 1, (l) => l === 1), null);
  assert.deepEqual(aggancia(d, [3.1, 3.1], 1, tutti), [3, 3]);
  assert.equal(aggancia(d, [-50, 0], 1, tutti), null);
});

test('due punti: gli stessi conti del server', { skip: !process.env.PYTHON && 'serve PYTHON (common/bim/piante.py)' }, () => {
  const casi = [[[[0, 0], [8000, 3000]], [[12, 5], [15, 13]], 0.001, false], [[[5, 5], [1, 9]], [[0, 0], [-3, 1]], 1, true], [[[0, 0], [0, 100]], [[3, 3], [3, 4]], 0.01, false]];
  const radice = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
  const py = JSON.parse(execFileSync(process.env.PYTHON, ['-c', 'import json,sys\nfrom common.bim import piante as P\nr=[]\nfor d,m,k,t in json.loads(sys.argv[1]):\n p=P.due_punti(d,m,k,t)\n r.append([p,P.applica(p,(7,11),k)])\nprint(json.dumps(r))',
    JSON.stringify(casi)], { cwd: radice, encoding: 'utf8' }));
  casi.forEach(([d, m, k, t], i) => {
    const a = duePunti(d, m, k, t);
    const [b, q] = py[i];
    for (const c of ['rotazione', 'scala', 'scala_trovata']) assert.ok(Math.abs(a[c] - b[c]) < 1e-6, `${i} ${c}`);
    applica(a, [7, 11], k).forEach((v, n) => assert.ok(Math.abs(v - q[n]) < 1e-6));
  });
});

test('due punti: portano dove si è toccato; troppo vicini', () => {
  const a = duePunti([[0, 0], [10, 0]], [[5, 5], [5, 15]], 1);
  assert.deepEqual(applica(a, [10, 0], 1).map((v) => Math.round(v * 1e9) / 1e9), [5, 15]);
  assert.equal(duePunti([[0, 0], [0, 0]], [[0, 0], [1, 1]], 1), null);
  assert.deepEqual(applica(null, [1000, 0], 0.001), [1, 0]);
});

test('i colori del CAD si vedono sui due sfondi', () => {
  assert.equal(coloreVisibile('#ffffff', false), '#1f2328');
  assert.equal(coloreVisibile('#000000', true), '#e6e8ec');
  assert.equal(coloreVisibile('#ff0000', true), '#ff0000');
});
