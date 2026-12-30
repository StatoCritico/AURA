// Nuvole di punti di prova: campiona le superfici di un IFC con il rumore di un laser scanner. Niente dati veri.
//
//   node tests/genera_nuvole.mjs modello.ifc uscita.las|.ply [punti=200000] [rumore_mm=3] [dx,dy,dz,gradi]
//
// L'ultimo argomento gira la nuvola attorno a Z (nell'origine) e poi la sposta: serve a provare l'allineamento.
// Colore dalla classe dell'elemento, intensità dall'inclinazione della faccia. Stessi argomenti, stesso file.
import fs from 'node:fs';
import path from 'node:path';
import { convertiIfc, ModelloFrammenti } from '../src/server/adattatore.js';

const [ifc, uscita, quanti = '200000', rumore = '3', sposta = '0,0,0,0'] = process.argv.slice(2);
if (!uscita) throw new Error('uso: genera_nuvole.mjs modello.ifc uscita.las|.ply [punti] [rumore_mm] [dx,dy,dz,gradi]');
const N = Number(quanti);
const [dx, dy, dz, gradi] = sposta.split(',').map(Number);
const [co, se] = [Math.cos((gradi * Math.PI) / 180), Math.sin((gradi * Math.PI) / 180)];

let seme = 20261225; // xorshift: ripetibile
const caso = () => {
  seme ^= seme << 13; seme ^= seme >>> 17; seme ^= seme << 5;
  return (seme >>> 0) / 4294967296;
};
const gauss = () => Math.sqrt(-2 * Math.log(caso() + 1e-12)) * Math.cos(2 * Math.PI * caso());

const m = await ModelloFrammenti.apri(await convertiIfc(ifc));
const NON = /SPACE|OPENING|VIRTUAL|GRID/;
const COLORI = { WALL: [214, 205, 190], SLAB: [150, 150, 155], DOOR: [150, 100, 60], WINDOW: [120, 170, 210], COLUMN: [190, 190, 190], PIPE: [60, 110, 180], DUCT: [180, 185, 60] };
const lati = []; // [ax,ay,az, ux,uy,uz, vx,vy,vz, r,g,b,i]
const somme = [];
let area = 0;
const ids = m.elementi.filter((id) => !NON.test(m.categoria(id)));
for (const [id, parti] of m.geometrie(ids)) {
  const c = COLORI[Object.keys(COLORI).find((k) => m.categoria(id).includes(k))] ?? [170, 120, 120];
  for (const { posizioni: p, indici } of parti) {
    for (let t = 0; t < indici.length; t += 3) {
      const [a, b, d] = [indici[t] * 3, indici[t + 1] * 3, indici[t + 2] * 3];
      const u = [0, 1, 2].map((k) => p[b + k] - p[a + k]);
      const v = [0, 1, 2].map((k) => p[d + k] - p[a + k]);
      const n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]];
      const l = Math.hypot(...n);
      if (!(l > 1e-9)) continue;
      area += l / 2;
      somme.push(area);
      lati.push([p[a], p[a + 1], p[a + 2], ...u, ...v, ...c, 8000 + 40000 * Math.abs(n[2] / l)]);
    }
  }
}
const T = Float64Array.from(lati.flat());
const S = Float64Array.from(somme);
const las = uscita.toLowerCase().endsWith('.las');
const RIGA = las ? 26 : 29; // PLY: x y z double, r g b uchar, intensity ushort
const fd = fs.openSync(uscita, 'w');
const min = [Infinity, Infinity, Infinity];
const max = [-Infinity, -Infinity, -Infinity];
const origine = [Math.floor(co * T[0] - se * T[1] + dx), Math.floor(se * T[0] + co * T[1] + dy), Math.floor(T[2] + dz)];
const testaLas = () => {
  const h = Buffer.alloc(227);
  h.write('LASF', 0); h[24] = 1; h[25] = 2;
  h.write('AURA prove', 26); h.write('genera_nuvole.mjs', 58);
  h.writeUInt16LE(227, 94); h.writeUInt32LE(227, 96); h[104] = 2; h.writeUInt16LE(26, 105); h.writeUInt32LE(N, 107);
  for (let k = 0; k < 3; k++) {
    h.writeDoubleLE(0.0001, 131 + k * 8); h.writeDoubleLE(origine[k], 155 + k * 8);
    h.writeDoubleLE(max[k], 179 + k * 16); h.writeDoubleLE(min[k], 187 + k * 16);
  }
  return h;
};
if (las) fs.writeSync(fd, testaLas());
else {
  fs.writeSync(fd, ['ply', 'format binary_little_endian 1.0', 'comment nuvola sintetica', `element vertex ${N}`,
    ...'xyz'.split('').map((a) => `property double ${a}`), ...['red', 'green', 'blue'].map((a) => `property uchar ${a}`),
    'property ushort intensity', 'end_header', ''].join('\n'));
}
const PEZZO = 100_000;
const b = Buffer.alloc(PEZZO * RIGA);
for (let fatti = 0; fatti < N;) {
  const n = Math.min(PEZZO, N - fatti);
  for (let q = 0; q < n; q++) {
    const x = caso() * area;
    let [lo, hi] = [0, S.length - 1];
    while (lo < hi) { const k = (lo + hi) >> 1; if (S[k] < x) lo = k + 1; else hi = k; }
    let [r, s] = [caso(), caso()];
    if (r + s > 1) [r, s] = [1 - r, 1 - s];
    const t = lo * 13;
    const p = [0, 1, 2].map((k) => T[t + k] + r * T[t + 3 + k] + s * T[t + 6 + k] + (gauss() * rumore) / 1000);
    const z = [co * p[0] - se * p[1] + dx, se * p[0] + co * p[1] + dy, p[2] + dz];
    for (let k = 0; k < 3; k++) { min[k] = Math.min(min[k], z[k]); max[k] = Math.max(max[k], z[k]); }
    const i = Math.max(0, Math.min(65535, Math.round(T[t + 12] + gauss() * 1500)));
    const col = [9, 10, 11].map((k) => Math.max(0, Math.min(255, Math.round(T[t + k] + gauss() * 6))));
    const o = q * RIGA;
    if (las) {
      for (let k = 0; k < 3; k++) b.writeInt32LE(Math.round((z[k] - origine[k]) / 0.0001), o + k * 4);
      b.writeUInt16LE(i, o + 12); b[o + 14] = 0x11; b[o + 15] = 1; b[o + 16] = b[o + 17] = 0; b.writeUInt16LE(0, o + 18);
      for (let k = 0; k < 3; k++) b.writeUInt16LE(col[k] * 257, o + 20 + k * 2);
    } else {
      for (let k = 0; k < 3; k++) { b.writeDoubleLE(z[k], o + k * 8); b[o + 24 + k] = col[k]; }
      b.writeUInt16LE(i, o + 27);
    }
  }
  fs.writeSync(fd, b, 0, n * RIGA);
  fatti += n;
}
if (las) fs.writeSync(fd, testaLas(), 0, 227, 0);
fs.closeSync(fd);
console.log(JSON.stringify({ file: path.basename(uscita), punti: N, area_m2: Math.round(area), min, max, mb: Math.round(fs.statSync(uscita).size / 1048576) }));
process.exit(0);
