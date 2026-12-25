// Fase stretta del clash: un solido (una mesh di un elemento) con il suo BVH e le misure fra due solidi.
//
// PROFONDITÀ. La compenetrazione di due solidi A e B si misura nel punto comune che sta più dentro a tutti e due:
//     profondità = max su p ∈ A∩B di d_A(p) + d_B(p),   d_X(p) = distanza di p dalla superficie di X
// È la stima (mai per eccesso) dello spostamento che serve a separarli: due facce sovrapposte di t danno t, due copie della
// stessa lastra il suo spessore, un cubo tutto dentro un blocco la strada per farlo uscire, anche se i triangoli non si
// toccano. Lungo qualunque direzione la separazione è almeno la profondità: per questo le direzioni delle facce bastano a
// scartare i contatti piani.
import {
  BufferAttribute, BufferGeometry, DoubleSide, Line3, Matrix4, Ray, Sphere, Vector3,
} from 'three';
import { MeshBVH } from 'three-mesh-bvh';

const IDENTITA = new Matrix4();
const VISTE = [
  new Vector3(0.5773, 0.2113, 0.7887).normalize(), new Vector3(-0.3217, 0.8461, 0.4251).normalize(),
  new Vector3(0.1531, -0.6173, 0.7717).normalize(),
];
const MAX_DIREZIONI = 48;

/** Salda i vertici coincidenti: dice se la mesh è chiusa e dà un vertice per ogni guscio separato. */
export function topologia(p, indici) {
  const n = p.length / 3;
  const canonico = new Uint32Array(n);
  const visti = new Map();
  for (let i = 0; i < n; i++) {
    const k = `${Math.round(p[i * 3] * 1e5)},${Math.round(p[i * 3 + 1] * 1e5)},${Math.round(p[i * 3 + 2] * 1e5)}`;
    const j = visti.get(k);
    if (j === undefined) { visti.set(k, i); canonico[i] = i; } else canonico[i] = j;
  }
  const padre = Uint32Array.from({ length: n }, (_, i) => i);
  const trova = (i) => { while (padre[i] !== i) { padre[i] = padre[padre[i]]; i = padre[i]; } return i; };
  const spigoli = new Map(); const bilancio = new Map();
  for (let i = 0; i + 2 < indici.length; i += 3) {
    const t = [canonico[indici[i]], canonico[indici[i + 1]], canonico[indici[i + 2]]];
    if (t[0] === t[1] || t[1] === t[2] || t[0] === t[2]) continue;
    for (let k = 0; k < 3; k++) {
      const a = t[k]; const b = t[(k + 1) % 3];
      const ra = trova(a); const rb = trova(b);
      if (ra !== rb) padre[Math.max(ra, rb)] = Math.min(ra, rb);
      const chiave = Math.min(a, b) * n + Math.max(a, b);
      spigoli.set(chiave, (spigoli.get(chiave) ?? 0) + 1);
      bilancio.set(chiave, (bilancio.get(chiave) ?? 0) + (a < b ? 1 : -1));
    }
  }
  // ogni spigolo percorso una volta per verso: le normali guardano tutte dalla stessa parte
  let aperti = 0;
  let versi = true;
  for (const [k, c] of spigoli) { if (c % 2) aperti++; if (c !== 2 || bilancio.get(k) !== 0) versi = false; }
  const gusci = new Set();
  for (const i of indici) gusci.add(trova(canonico[i]));
  return { chiusa: spigoli.size > 0 && aperti === 0, orientata: versi, spigoliAperti: aperti, spigoli: spigoli.size, gusci: [...gusci].sort((a, b) => a - b) };
}

export class Solido {
  /** @param {{posizioni: Float64Array, indici}} parte @param {number[]} origine punto vicino, per non perdere cifre in Float32 */
  constructor(parte, origine) {
    const n = parte.posizioni.length;
    this.p = new Float32Array(n);
    for (let i = 0; i < n; i++) this.p[i] = parte.posizioni[i] - origine[i % 3];
    this.indici = Uint32Array.from(parte.indici);
    this.box = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity];
    for (const j of this.indici) {
      for (let k = 0; k < 3; k++) {
        const v = this.p[j * 3 + k];
        if (v < this.box[k]) this.box[k] = v;
        if (v > this.box[k + 3]) this.box[k + 3] = v;
      }
    }
    this.geometria = new BufferGeometry();
    this.geometria.setAttribute('position', new BufferAttribute(this.p, 3));
    this.geometria.setIndex(new BufferAttribute(this.indici, 1));
    this.bvh = new MeshBVH(this.geometria);
    this.geometria.boundsTree = this.bvh;
    const t = topologia(this.p, this.indici);
    // Le mesh da IFC hanno spesso giunti a T (spigoli spezzati da una parte sola): sono solidi lo stesso.
    this.gusci = t.gusci.map((i) => new Vector3(this.p[i * 3], this.p[i * 3 + 1], this.p[i * 3 + 2]));
    this.pieno = t.chiusa || this.#pienoARaggi();
    // Con un guscio solo, chiuso e con le normali concordi, il lato si legge dalla faccia più vicina, senza raggi.
    this.normaliFuori = t.chiusa && t.orientata && this.gusci.length === 1 ? Math.sign(this.#volume()) : 0;
  }

  get triangoli() { return this.indici.length / 3; }

  /** Una mesh con spigoli aperti è un solido se i raggi che la attraversano entrano tante volte quante escono. */
  #pienoARaggi() {
    let coerenti = 0; let provati = 0;
    const ray = new Ray();
    const passo = Math.max(1, Math.floor(this.triangoli / 24));
    const lato = Math.hypot(this.box[3] - this.box[0], this.box[4] - this.box[1], this.box[5] - this.box[2]) + 1;
    for (let t = 0; t < this.triangoli; t += passo) {
      const c = new Vector3();
      for (let k = 0; k < 3; k++) c.add(new Vector3().fromArray(this.p, this.indici[t * 3 + k] * 3));
      c.divideScalar(3);
      const verso = VISTE[(t / passo) % 3];
      ray.origin.copy(c).addScaledVector(verso, -lato);
      ray.direction.copy(verso);
      let giri = 0; let colpi = 0;
      for (const h of this.bvh.raycast(ray, DoubleSide)) { giri += this.#segno(h, verso); colpi++; }
      if (!colpi) continue;
      provati++;
      if (giri === 0 && colpi >= 2) coerenti++;
    }
    return provati > 0 && coerenti / provati >= 0.9;
  }

  #segno(colpo, verso) {
    // normale dal triangolo (raycast può girarla verso il raggio)
    const a = this.indici[colpo.faceIndex * 3] * 3; const b = this.indici[colpo.faceIndex * 3 + 1] * 3;
    const c = this.indici[colpo.faceIndex * 3 + 2] * 3; const p = this.p;
    const ux = p[b] - p[a]; const uy = p[b + 1] - p[a + 1]; const uz = p[b + 2] - p[a + 2];
    const vx = p[c] - p[a]; const vy = p[c + 1] - p[a + 1]; const vz = p[c + 2] - p[a + 2];
    return Math.sign((uy * vz - uz * vy) * verso.x + (uz * vx - ux * vz) * verso.y + (ux * vy - uy * vx) * verso.z);
  }

  contiene(punto) {
    if (!this.pieno) return false;
    const b = this.box;
    if (punto.x < b[0] || punto.y < b[1] || punto.z < b[2] || punto.x > b[3] || punto.y > b[4] || punto.z > b[5]) return false;
    let voti = 0;
    const ray = new Ray(punto);
    for (let i = 0; i < 3; i++) {
      ray.direction.copy(VISTE[i]);
      let giri = 0;
      for (const h of this.bvh.raycast(ray, DoubleSide)) giri += this.#segno(h, VISTE[i]);
      if (giri !== 0) voti++;
      if (voti === 2 || voti + 2 - i < 2) break;
    }
    return voti >= 2;
  }

  #volume() {
    const { p, indici } = this; const o = new Vector3().fromArray(p, indici[0] * 3);
    const [a, b, c] = [new Vector3(), new Vector3(), new Vector3()];
    let v = 0;
    for (let i = 0; i < indici.length; i += 3) {
      a.fromArray(p, indici[i] * 3).sub(o); b.fromArray(p, indici[i + 1] * 3).sub(o); c.fromArray(p, indici[i + 2] * 3).sub(o);
      v += a.dot(b.cross(c));
    }
    return Math.abs(v) > 1e-12 ? v : 0;
  }

  distanzaSuperficie(punto) { return this.bvh.closestPointToPoint(punto, {}).distance; }

  /** Positiva dentro il solido, negativa fuori. */
  distanzaConSegno(punto) {
    const colpo = this.bvh.closestPointToPoint(punto, {});
    const d = colpo.distance;
    if (this.normaliFuori && d > 1e-5) {
      const { p, indici } = this; const f = colpo.faceIndex * 3;
      const [a, b, c] = [0, 1, 2].map((k) => indici[f + k] * 3);
      const ux = p[b] - p[a]; const uy = p[b + 1] - p[a + 1]; const uz = p[b + 2] - p[a + 2];
      const vx = p[c] - p[a]; const vy = p[c + 1] - p[a + 1]; const vz = p[c + 2] - p[a + 2];
      const nx = uy * vz - uz * vy; const ny = uz * vx - ux * vz; const nz = ux * vy - uy * vx;
      const s = nx * (punto.x - colpo.point.x) + ny * (punto.y - colpo.point.y) + nz * (punto.z - colpo.point.z);
      // solo se il punto più vicino sta dentro la faccia (visuale perpendicolare): su spigoli e vertici decidono i raggi
      if (Math.abs(s) > 0.99999 * d * Math.hypot(nx, ny, nz)) return s * this.normaliFuori < 0 ? d : -d;
    }
    return this.contiene(punto) ? d : -d;
  }

  /** Normali delle facce senza ripetizioni, dalle più estese. */
  get direzioni() {
    if (this._direzioni) return this._direzioni;
    const aree = new Map();
    const { p, indici } = this;
    for (let i = 0; i < indici.length; i += 3) {
      const a = indici[i] * 3; const b = indici[i + 1] * 3; const c = indici[i + 2] * 3;
      const ux = p[b] - p[a]; const uy = p[b + 1] - p[a + 1]; const uz = p[b + 2] - p[a + 2];
      const vx = p[c] - p[a]; const vy = p[c + 1] - p[a + 1]; const vz = p[c + 2] - p[a + 2];
      let x = uy * vz - uz * vy; let y = uz * vx - ux * vz; let z = ux * vy - uy * vx;
      const l = Math.hypot(x, y, z);
      if (l < 1e-10) continue;
      const s = (Math.abs(x) > 1e-4 * l ? x : Math.abs(y) > 1e-4 * l ? y : z) < 0 ? -1 / l : 1 / l;
      x *= s; y *= s; z *= s;
      const k = `${Math.round(x * 1e3)},${Math.round(y * 1e3)},${Math.round(z * 1e3)}`;
      const v = aree.get(k);
      if (v) v[3] += l; else aree.set(k, [x, y, z, l]);
    }
    this._direzioni = [...aree.values()].sort((a, b) => b[3] - a[3]).slice(0, MAX_DIREZIONI);
    return this._direzioni;
  }

  /**
   * Piani delle facce dentro la sfera, se sono tutte parallele: {n, quote}; quote vuote se non ce ne sono.
   * null = facce di direzioni diverse.
   */
  strati(centro, raggio) {
    const sfera = new Sphere(centro, raggio);
    let n = null; let quote = []; let parallele = true;
    const m = new Vector3();
    this.bvh.shapecast({
      intersectsBounds: (box) => box.intersectsSphere(sfera),
      intersectsTriangle: (t) => {
        if (!t.intersectsSphere(sfera)) return false;
        t.getNormal(m);
        if (m.lengthSq() < 0.5) return false; // triangolo degenere
        if (!n) n = m.clone(); else if (Math.abs(n.dot(m)) < 0.99999) { parallele = false; return true; }
        const q = n.dot(t.a);
        if (!quote.some((x) => Math.abs(x - q) < 1e-5)) quote.push(q);
        return false;
      },
    });
    return parallele ? { n, quote } : null;
  }

  proiezione([x, y, z]) {
    let min = Infinity; let max = -Infinity;
    const { p } = this;
    for (let i = 0; i < p.length; i += 3) {
      const v = p[i] * x + p[i + 1] * y + p[i + 2] * z;
      if (v < min) min = v;
      if (v > max) max = v;
    }
    return [min, max];
  }

  libera() { this.geometria.dispose(); }
}

/** Il minore spostamento, fra le direzioni delle facce, che separa i due solidi: limite superiore della profondità. */
function spostamentoMinimo(a, b, basta) {
  let minimo = Infinity;
  for (const d of [...a.direzioni, ...b.direzioni]) {
    const [a0, a1] = a.proiezione(d); const [b0, b1] = b.proiezione(d);
    minimo = Math.min(minimo, a1 - b0, b1 - a0);
    if (minimo <= basta) return minimo;
  }
  return minimo;
}

function siToccano(a, b) { return a.bvh.intersectsGeometry(b.geometria, IDENTITA); }

/** Un vertice di un guscio di A dentro B, o di B dentro A. */
function dentro(a, b) {
  return a.gusci.find((v) => b.contiene(v)) ?? b.gusci.find((v) => a.contiene(v)) ?? null;
}

function puntiDiPartenza(a, b, box) {
  const punti = [new Vector3((box[0] + box[3]) / 2, (box[1] + box[4]) / 2, (box[2] + box[5]) / 2)];
  const media = new Vector3(); let quanti = 0;
  a.bvh.bvhcast(b.bvh, IDENTITA, {
    intersectsTriangles: (t1, t2) => {
      const linea = new Line3();
      // triangoli complanari: la libreria non dà un segmento e scrive (0,0,0)
      if (t1.intersectsTriangle(t2, linea, true) && (linea.start.lengthSq() || linea.end.lengthSq())) {
        const c = linea.getCenter(new Vector3());
        if (quanti < 8) punti.push(c.clone());
        media.add(c); quanti++;
      }
      return quanti >= 256;
    },
  });
  if (quanti) punti.push(media.divideScalar(quanti));
  for (const [x, y] of [[a, b], [b, a]]) {
    const n = x.p.length / 3; const passo = Math.max(1, Math.floor(n / 200));
    let presi = 0;
    for (let i = 0; i < n && presi < 12; i += passo) {
      const v = new Vector3().fromArray(x.p, i * 3);
      if (y.contiene(v)) { punti.push(v); presi++; }
    }
  }
  return punti;
}

/**
 * Vero se dentro la cella (centro c, raggio r) i due solidi sono strati piani paralleli e il loro comune non supera la
 * tolleranza. È il caso delle facce a contatto: evita di dividere tutta l'area in celle minuscole.
 */
function contattoPiano(a, b, c, r, da, db, tolleranza) {
  const sa = a.strati(c, r + tolleranza);
  const sb = sa && b.strati(c, r + tolleranza);
  const n = sa?.n ?? sb?.n;
  if (!sb || !n || (sa.n && sb.n && Math.abs(sa.n.dot(sb.n)) < 0.99999)) return false;
  const qa = sa.quote; const qb = sb.n && sa.n && sa.n.dot(sb.n) < 0 ? sb.quote.map((x) => -x) : sb.quote;
  const s0 = n.dot(c);
  // dentro o fuori: lo stato nel centro cambia a ogni piano attraversato
  const interno = (s, quote, d) => (quote.filter((q) => (q > s) !== (q > s0)).length % 2 === 0) === (d > 0);
  const lontano = (s, quote) => quote.reduce((m, q) => Math.min(m, Math.abs(q - s)), Infinity);
  const tagli = [s0 - r, s0 + r, ...[...qa, ...qb].filter((q) => Math.abs(q - s0) < r)].sort((x, y) => x - y);
  for (let i = 0; i + 1 < tagli.length; i++) {
    const [x, y] = [tagli[i], tagli[i + 1]];
    if (y - x < 1e-9) continue;
    const mezzo = (x + y) / 2;
    if (!interno(mezzo, qa, da) || !interno(mezzo, qb, db)) continue;
    const cime = [qa, qb].flatMap((quote) => {
      const ordinate = [...quote].sort((p, q) => p - q);
      return ordinate.slice(1).map((q, k) => (q + ordinate[k]) / 2);
    }).filter((q) => q > x && q < y);
    for (const s of [x, y, ...cime]) if (lontano(s, qa) + lontano(s, qb) > tolleranza) return false;
  }
  return true;
}

/**
 * Compenetrazione di due solidi oltre la tolleranza (metri).
 * @returns {null | {profondita, punto: Vector3, incerta?: true, approssimata?: true}} null = nessuna; `incerta` = contatto
 *   complesso esaminato solo per campioni, senza trovare niente oltre la tolleranza (mai data per clash: si conta a parte)
 */
export function compenetrazione(a, b, tolleranza, proveMassime = 4000) {
  tolleranza = Math.max(tolleranza, 1e-4); // sotto il decimo di millimetro è rumore dei numeri, non compenetrazione
  const box = [0, 1, 2].map((k) => Math.max(a.box[k], b.box[k])).concat([3, 4, 5].map((k) => Math.min(a.box[k], b.box[k])));
  if (!a.pieno && !b.pieno) {
    // due superfici senza volume: una profondità non esiste, conta se si attraversano
    if (!siToccano(a, b)) return null;
    const punti = puntiDiPartenza(a, b, box);
    return { profondita: 0, punto: punti[punti.length - 1], approssimata: true };
  }
  if (spostamentoMinimo(a, b, tolleranza) <= tolleranza) return null;
  if (!siToccano(a, b) && !dentro(a, b)) return null;

  let prove = 0;
  // per un punto qualunque la somma con segno non supera la profondità: se è oltre la tolleranza, il clash è certo
  const segni = (p) => { prove++; return [a.distanzaConSegno(p), b.distanzaConSegno(p)]; };
  const valore = ([da, db]) => da + db;

  const partenze = puntiDiPartenza(a, b, box)
    .map((punto) => ({ punto, v: valore(segni(punto)) })).sort((x, y) => y.v - x.v);
  const estensione = Math.max(box[3] - box[0], box[4] - box[1], box[5] - box[2]);
  const sali = (inizio) => {
    let { punto, v } = inizio;
    for (let passo = estensione / 4; passo > 2e-4;) {
      let meglio = null;
      for (const [x, y, z] of [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]) {
        const q = new Vector3(punto.x + x * passo, punto.y + y * passo, punto.z + z * passo);
        const w = valore(segni(q));
        if (w > (meglio?.v ?? v) + 1e-6) meglio = { punto: q, v: w };
      }
      if (meglio) ({ punto, v } = meglio); else passo /= 2;
      if (prove > 3000) break;
    }
    return { punto, v };
  };
  let migliore = partenze[0];
  for (const inizio of partenze.slice(0, 2)) { const s = sali(inizio); if (s.v > migliore.v) migliore = s; }
  if (migliore.v > tolleranza) return { profondita: migliore.v, punto: migliore.punto };

  // Non trovata salendo: si divide il riquadro comune in celle e si scartano quelle che non possono superare la tolleranza.
  // Qui si esclude con certezza solo oltre il doppio della tolleranza: fra una e due volte vale la ricerca fatta sopra
  // (e il centro di ogni cella). È il prezzo per finire in tempo sulle travi sagomate attorno ai pilastri tondi.
  const margine = Math.max(tolleranza * 2, 1e-3);
  let celle = [[(box[0] + box[3]) / 2, (box[1] + box[4]) / 2, (box[2] + box[5]) / 2,
    (box[3] - box[0]) / 2, (box[4] - box[1]) / 2, (box[5] - box[2]) / 2]];
  prove = 0;
  const p = new Vector3();
  while (celle.length) {
    const prossime = [];
    for (const [x, y, z, hx, hy, hz] of celle) {
      if (prove >= proveMassime) return { profondita: Math.max(0, migliore.v), punto: migliore.punto, incerta: true };
      p.set(x, y, z);
      const [da, db] = segni(p);
      const r = Math.hypot(hx, hy, hz);
      const v = valore([da, db]);
      if (v > tolleranza) { const s = sali({ punto: p.clone(), v }); return { profondita: s.v, punto: s.punto }; }
      if (Math.min(da, db) < -r || v + 2 * r <= margine) continue;
      if (contattoPiano(a, b, p, r, da, db, tolleranza * 1.25)) continue;
      // si divide solo lungo i lati lunghi: le zone di contatto sono piatte
      const lungo = Math.max(hx, hy, hz) / 2;
      const [nx, ny, nz] = [hx > lungo ? 2 : 1, hy > lungo ? 2 : 1, hz > lungo ? 2 : 1];
      for (let i = 0; i < nx; i++) for (let j = 0; j < ny; j++) for (let k = 0; k < nz; k++) {
        prossime.push([x + (nx - 1) * hx * (i - 0.5), y + (ny - 1) * hy * (j - 0.5), z + (nz - 1) * hz * (k - 0.5), hx / nx, hy / ny, hz / nz]);
      }
    }
    celle = prossime;
  }
  return null;
}

/** Distanza minima se è minore di `massima` (metri), altrimenti null; 0 se si toccano o uno è dentro l'altro. */
export function distanza(a, b, massima) {
  const interno = dentro(a, b);
  if (interno) return { distanza: 0, punto: interno.clone() };
  const t1 = {}; const t2 = {};
  const esito = a.bvh.closestPointToGeometry(b.geometria, IDENTITA, t1, t2, 0, massima);
  if (!esito || !(esito.distance < massima)) return null;
  if (esito.distance < 1e-6) {
    // facce a contatto: il punto della libreria può essere (0,0,0), si dà il centro del riquadro comune
    const [p, q] = [a.box, b.box];
    const c = [0, 1, 2].map((k) => (Math.max(p[k], q[k]) + Math.min(p[k + 3], q[k + 3])) / 2);
    return { distanza: 0, punto: new Vector3(...c) };
  }
  return { distanza: esito.distance, punto: t1.point.clone().add(t2.point).multiplyScalar(0.5) };
}

/** Scostamento massimo fra i vertici di due elementi (insiemi di solidi) e la superficie dell'altro; null se oltre `tolleranza`. */
export function scostamento(partiA, partiB, tolleranza) {
  let massimo = 0;
  const p = new Vector3();
  for (const [x, y] of [[partiA, partiB], [partiB, partiA]]) {
    for (const s of x) {
      const n = s.p.length / 3; const passo = Math.max(1, Math.floor(n / 3000));
      for (let i = 0; i < n; i += passo) {
        p.fromArray(s.p, i * 3);
        let d = Infinity;
        for (const t of y) d = Math.min(d, t.distanzaSuperficie(p));
        if (d > tolleranza) return null;
        massimo = Math.max(massimo, d);
      }
    }
  }
  return massimo;
}
