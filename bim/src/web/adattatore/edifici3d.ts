/**
 * Geometria degli edifici dei dintorni: muri fino al tetto, falde, volumi tecnici, finestre ipotetiche. I corpi arrivano da
 * /mappa3d/aura_corpi.js (gli stessi della vista «Modello» della mappa). Regole riprese da `costruisci()` di vista3d.js di
 * EuGEnio (© 2026 Paolo Bianco – Stato Critico, AGPL-3.0), che disegna solo dentro MapLibre: qui le finestre sono facce
 * appena fuori dal muro e non uno shader, perché la scena è quella del modello. I calcoli (piani, falde, muri in aderenza,
 * edifici senza finestre) sono i suoi, chiamati da `EUGENIO_VISTA3D._calcoli`.
 */
import * as THREE from "three";
import { dentro, type Punto } from "../dati/collocazione";

type P3 = [number, number, number];
interface Falda { pts: P3[]; z: (p: number[]) => number }
interface Piani { n: number; interpiano: number; piano_terra: number }
interface Volume { ring: Punto[]; base: number; alto: number }
interface Pezzo {
  ring: Punto[]; gronda: number; colmo: number | null; forma: string | null; falde3d: P3[][] | null;
  volumi: Volume[]; piani: unknown; appoggio: { lato?: number } | null;
}
export interface Corpo {
  id: string | number; ring: Punto[]; buchi?: Punto[][]; gronda: number; pezzi?: Pezzo[] | null; volumi?: Volume[] | null;
  appoggio?: { lato?: number } | null; formaRilievo?: string | null; [k: string]: unknown;
}
export interface Calcoli {
  pianiDi(c: unknown): Piani;
  senzaFinestre(c: unknown): string | null;
  faldeDi(c: unknown): Falda[];
  coperti(a: Punto, b: Punto, altri: { anelli: Punto[][] }[]): [number, number][];
}
export interface Edifici3d {
  areaCorpo(c: { ring: Punto[]; buchi: Punto[][] }): number;
  centroide(r: Punto[]): Punto;
  faldeStimate(c: unknown, forma: string | null): { falde: unknown[] } | null;
}
const LARG = 1.2, ALT = 1.5, DAV = 0.9, RAPPORTO = 1 / 8, VETRATA_MAX = 0.35, CAMPATA_MIN = LARG + 0.8;
const BASE = "#c9c2b6", VETRO = "#5b7486";
const NIENTE_FINESTRE = /^(shed|capanne_ripetute|botte|botti_ripetute)$/;

/** Triangoli di molti corpi in una maglia sola: per nasconderne uno si rifà l'elenco dei triangoli, non la geometria. */
export class Strato {
  readonly maglia: THREE.Mesh<THREE.BufferGeometry, THREE.MeshLambertMaterial>;
  readonly #gamme: [number, number][];

  constructor(posizioni: number[], colori: number[] | null, gamme: [number, number][], materiale: THREE.MeshLambertMaterial) {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute(posizioni, 3));
    if (colori) g.setAttribute("color", new THREE.Float32BufferAttribute(colori, 3));
    g.computeVertexNormals();
    this.#gamme = gamme;
    this.maglia = new THREE.Mesh(g, materiale);
    this.mostra(() => true);
    g.computeBoundingSphere();
  }
  mostra(si: (corpo: number) => boolean): void {
    let n = 0;
    this.#gamme.forEach(([da, a], i) => { if (si(i)) n += a - da; });
    const indici = new Uint32Array(n);
    let k = 0;
    this.#gamme.forEach(([da, a], i) => { if (si(i)) for (let j = da; j < a; j++) indici[k++] = j; });
    this.maglia.geometry.setIndex(new THREE.BufferAttribute(indici, 1));
  }
  chiudi(): void {
    this.maglia.geometry.dispose();
    this.maglia.material.dispose();
  }
}

const aperto = (r: Punto[]): Punto[] => {
  const o = r.slice();
  while (o.length > 1 && o[0][0] === o[o.length - 1][0] && o[0][1] === o[o.length - 1][1]) o.pop();
  return o;
};
const areaSegno = (r: Punto[]): number => r.reduce((s, a, i) => {
  const b = r[(i + 1) % r.length];
  return s + a[0] * b[1] - b[0] * a[1];
}, 0) / 2;
const sulLato = (p: Punto, r: Punto[], d: number): boolean => r.some((a, i) => {
  const b = r[(i + 1) % r.length], ex = b[0] - a[0], ey = b[1] - a[1];
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * ex + (p[1] - a[1]) * ey) / (ex * ex + ey * ey || 1e-12)));
  return Math.hypot(a[0] + t * ex - p[0], a[1] + t * ey - p[1]) < d;
});

interface Voce {
  corpo: number; c: Corpo; ring: Punto[]; buchi: Punto[][]; anelli: Punto[][]; riquadro: [number, number, number, number];
  gronda: number; falde: Falda[]; piani: Piani; volumi: Volume[]; lato: number | null;
}
function voci(corpi: Corpo[], K: Calcoli, E: Edifici3d): Voce[] {
  const fuori: Voce[] = [];
  const metti = (corpo: number, c: Corpo, ring: Punto[], buchi: Punto[][], gronda: number, falde: Falda[], piani: Piani,
    volumi: Volume[] | null | undefined, appoggio: { lato?: number } | null | undefined) => {
    const xs = ring.map((p) => p[0]), ys = ring.map((p) => p[1]);
    const lato = appoggio && Number.isFinite(Number(appoggio.lato)) && appoggio.lato != null ? Number(appoggio.lato) : null;
    fuori.push({ corpo, c, ring, buchi, anelli: [ring, ...buchi], gronda, falde, piani, volumi: volumi ?? [], lato,
      riquadro: [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] });
  };
  corpi.forEach((c, i) => {
    const ring = aperto(c.ring), buchi = (c.buchi ?? []).map(aperto).filter((b) => b.length >= 3);
    if (ring.length < 3 || !(c.gronda > 0)) return;
    if (!c.pezzi || c.pezzi.length < 2) return metti(i, c, ring, buchi, c.gronda, K.faldeDi(c), K.pianiDi(c), c.volumi, c.appoggio);
    const intere = K.faldeDi(c);
    for (const q of c.pezzi) {
      const r = aperto(q.ring);
      if (r.length < 3 || !(q.gronda > 0)) continue;
      let f = q.falde3d?.length ? K.faldeDi({ falde3d: q.falde3d }) : [];
      if (!f.length) f = intere.filter((x) => dentro(E.centroide(x.pts.map((v) => [v[0], v[1]])), r));
      if (!f.length && q.colmo !== null && q.colmo > q.gronda + 0.3 && q.forma !== "piano") {
        const s = E.faldeStimate({ ring: r, buchi: [], gronda: q.gronda, colmo: q.colmo }, q.forma);
        if (s) f = K.faldeDi({ falde: s.falde });
      }
      if (q.forma === "piano") f = [];
      metti(i, c, r, [], q.gronda, f, K.pianiDi({ ...c, ring: r, buchi: [], gronda: q.gronda, piani: null, pianiDato: q.piani ?? null, pezzi: null }),
        q.volumi, q.appoggio ?? c.appoggio);
    }
  });
  return fuori;
}

/** Edifici e finestre, in metri: x a est, y in alto, z a sud (il nord è −z). */
export function costruisciEdifici(corpi: Corpo[], K: Calcoli, E: Edifici3d): { edifici: Strato; finestre: Strato } {
  const P: number[] = [], C: number[] = [], F: number[] = [];
  const gammeP: [number, number][] = [], gammeF: [number, number][] = [];
  const base = new THREE.Color(BASE);
  const tinta = (k: number): P3 => [Math.min(1, base.r * k), Math.min(1, base.g * k), Math.min(1, base.b * k)];
  const punto = (x: number, y: number, z: number, c: P3) => { P.push(x, z, -y); C.push(...c); };
  const quad = (a: Punto, b: Punto, za: number, zb: number, ta: number, tb: number, c: P3) => {
    for (const [p, z] of [[a, za], [b, zb], [b, tb], [a, za], [b, tb], [a, ta]] as [Punto, number][]) punto(p[0], p[1], z, c);
  };
  const superficie = (esterno: P3[], fori: P3[][], c: P3) => {
    const v2 = (r: P3[]) => r.map((q) => new THREE.Vector2(q[0], q[1]));
    const tutti = esterno.concat(...fori);
    let triangoli: number[][] = [];
    try { triangoli = THREE.ShapeUtils.triangulateShape(v2(esterno), fori.map(v2)); } catch { /* sagoma che si interseca */ }
    for (const [i, j, k] of triangoli) {
      const [a, b, d] = [tutti[i], tutti[j], tutti[k]];
      const su = (b[0] - a[0]) * (d[1] - a[1]) - (d[0] - a[0]) * (b[1] - a[1]) > 0;
      for (const q of su ? [a, b, d] : [a, d, b]) punto(q[0], q[1], q[2], c);
    }
  };
  const elenco = voci(corpi, K, E);
  const vicini = (r: [number, number, number, number], x: Voce) => elenco.filter((y) => y !== x
    && y.riquadro[0] <= r[2] + 0.5 && y.riquadro[2] >= r[0] - 0.5 && y.riquadro[1] <= r[3] + 0.5 && y.riquadro[3] >= r[1] - 0.5);

  for (let i = 0, v = 0; i < corpi.length; i++) {
    const daP = P.length / 3, daF = F.length / 3;
    for (; v < elenco.length && elenco[v].corpo === i; v++) disegna(elenco[v]);
    gammeP.push([daP, P.length / 3]);
    gammeF.push([daF, F.length / 3]);
  }

  function disegna(x: Voce): void {
    const { falde, gronda } = x;
    const attorno = vicini(x.riquadro, x);
    const quotaTetto = (p: Punto): number => {
      let z = -Infinity;
      for (const f of falde) {
        const r = f.pts.map((q): Punto => [q[0], q[1]]);
        if (dentro(p, r) || sulLato(p, r, 0.2)) z = Math.max(z, f.z(p));
      }
      return Number.isFinite(z) ? Math.max(z, 0.2) : gronda;
    };
    const lati: { a: Punto; b: Punto; L: number; coperti: [number, number][]; esposti: [number, number][] }[] = [];
    x.anelli.forEach((r, k) => {
      const giusto = k === 0 ? areaSegno(r) > 0 : areaSegno(r) < 0; // esterno a destra di a→b
      r.forEach((p, i) => {
        const q = r[(i + 1) % r.length];
        const [a, b] = giusto ? [p, q] : [q, p];
        const L = Math.hypot(b[0] - a[0], b[1] - a[1]);
        if (L < 0.05) return;
        const coperti = K.coperti(a, b, attorno);
        const esposti: [number, number][] = [];
        let t = 0;
        for (const [lo, hi] of coperti) {
          if (lo - t >= CAMPATA_MIN) esposti.push([t, lo]);
          t = Math.max(t, hi);
        }
        if (L - t >= CAMPATA_MIN) esposti.push([t, L]);
        // tetto a una falda appoggiato a un vicino: niente finestre sul lato alto
        const verso = ((Math.atan2(b[1] - a[1], a[0] - b[0]) * 180) / Math.PI + 360) % 360;
        const cieco = x.lato !== null && Math.abs(((verso - x.lato + 540) % 360) - 180) < 45;
        lati.push({ a, b, L, coperti, esposti: cieco ? [] : esposti });
      });
    });
    const senza = x.piani.n < 1 || NIENTE_FINESTRE.test(x.c.formaRilievo ?? "") || K.senzaFinestre({ ...x.c, gronda });
    const esposta = lati.reduce((s, l) => s + l.esposti.reduce((t, [lo, hi]) => t + hi - lo, 0), 0);
    const perPiano = (E.areaCorpo({ ring: x.ring, buchi: x.buchi }) * RAPPORTO) / (LARG * ALT);
    const passo = senza || esposta < CAMPATA_MIN || perPiano <= 0 ? 0
      : Math.max(esposta / perPiano, CAMPATA_MIN, (LARG * ALT) / (VETRATA_MAX * Math.max(x.piani.interpiano, 2.4)));

    for (const l of lati) {
      const ux = (l.b[0] - l.a[0]) / l.L, uy = (l.b[1] - l.a[1]) / l.L;
      const su = (t: number): Punto => [l.a[0] + ux * t, l.a[1] + uy * t];
      // il muro cambia quota dove lo tocca o lo attraversa il lato di una falda
      const tagli = new Set([0, l.L]);
      for (const f of falde) f.pts.forEach((p, i) => {
        const q = f.pts[(i + 1) % f.pts.length], wx = p[0] - l.a[0], wy = p[1] - l.a[1];
        const t = wx * ux + wy * uy;
        if (Math.abs(wx * uy - wy * ux) < 0.1 && t > 0.02 && t < l.L - 0.02) tagli.add(t);
        const ex = q[0] - p[0], ey = q[1] - p[1], den = ux * ey - uy * ex;
        if (Math.abs(den) < 1e-9) return;
        const tt = (wx * ey - wy * ex) / den, ss = (wx * uy - wy * ux) / den;
        if (ss > 0 && ss < 1 && tt > 0.02 && tt < l.L - 0.02) tagli.add(tt);
      });
      const ts = [...tagli].sort((p, q) => p - q);
      for (let i = 0; i + 1 < ts.length; i++) {
        const a = su(ts[i]), b = su(ts[i + 1]);
        quad(a, b, 0, 0, quotaTetto(a), quotaTetto(b), tinta(1));
      }
      if (passo > 0) for (const [lo, hi] of l.esposti) {
        const n = Math.floor((hi - lo) / passo), campata = (hi - lo) / Math.max(1, n);
        for (let k = 0; k < x.piani.n && n > 0; k++) {
          const terra = k === 0 ? 0 : x.piani.piano_terra + (k - 1) * x.piani.interpiano;
          const alto = Math.min(DAV + ALT, (k === 0 ? x.piani.piano_terra : x.piani.interpiano) - 0.25);
          if (alto < DAV + 0.6 || terra + alto > gronda - 0.1) continue;
          for (let j = 0; j < n; j++) {
            const m = lo + campata * (j + 0.5);
            const [p, q] = [su(m - LARG / 2), su(m + LARG / 2)].map(([e, o]): Punto => [e + uy * 0.05, o - ux * 0.05]);
            for (const [g, z] of [[p, DAV], [q, DAV], [q, alto], [p, DAV], [q, alto], [p, alto]] as [Punto, number][]) F.push(g[0], terra + z, -g[1]);
          }
        }
      }
    }
    const piatto = (r: Punto[], z: number) => r.map(([e, o]): P3 => [e, o, z]);
    if (!falde.length) superficie(piatto(x.ring, gronda), x.buchi.map((b) => piatto(b, gronda)), tinta(0.93));
    else {
      const sotto = Math.max(0.1, gronda - 0.3); // chiude i buchi se le falde non coprono tutta la pianta
      superficie(piatto(x.ring, sotto), x.buchi.map((b) => piatto(b, sotto)), tinta(0.93));
      for (const f of falde) {
        const n = new THREE.Vector3();
        f.pts.forEach((a, i) => {
          const b = f.pts[(i + 1) % f.pts.length];
          n.x += (a[1] - b[1]) * (a[2] + b[2]);
          n.y += (a[2] - b[2]) * (a[0] + b[0]);
          n.z += (a[0] - b[0]) * (a[1] + b[1]);
        });
        if (n.z < 0) n.negate();
        const ripida = Math.min(1, Math.atan2(Math.hypot(n.x, n.y), n.z || 1e-9) / (Math.PI / 9));
        superficie(f.pts, [], tinta(0.82 * (1 + ripida * (0.22 * Math.cos(Math.atan2(n.x, n.y) - 1.75 * Math.PI) - 0.08))));
        // falde che non combaciano: sotto i lati interni una chiusura fino al piano di gronda
        f.pts.forEach((p, i) => {
          const q = f.pts[(i + 1) % f.pts.length], m: Punto = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
          if (!dentro(m, x.ring) || x.buchi.some((b) => dentro(m, b)) || x.anelli.some((r) => sulLato(m, r, 0.3))) return;
          if (Math.max(p[2], q[2]) > sotto + 0.05) quad([p[0], p[1]], [q[0], q[1]], sotto, sotto, Math.max(p[2], sotto), Math.max(q[2], sotto), tinta(0.8));
        });
      }
    }
    for (const t of x.volumi) {
      const r = aperto(t.ring);
      if (r.length < 3) continue;
      r.forEach((a, i) => quad(a, r[(i + 1) % r.length], t.base, t.base, t.alto, t.alto, tinta(0.72)));
      superficie(piatto(r, t.alto), [], tinta(0.8));
    }
  }
  const lato = THREE.DoubleSide;
  return {
    edifici: new Strato(P, C, gammeP, new THREE.MeshLambertMaterial({ vertexColors: true, side: lato, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 })),
    finestre: new Strato(F, null, gammeF, new THREE.MeshLambertMaterial({ color: VETRO, side: lato })),
  };
}
