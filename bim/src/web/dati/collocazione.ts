import type { ElementoIndice } from "../tipi";

/**
 * Dove sta il modello nei dintorni. Il piano dei dintorni è in metri: x a est, y a nord, quota 0 a terra (la mappa è piatta).
 * `cx, cy` è un punto dell'IFC (il centro del modello), che sta in `est, nord`; `rotazione` è l'angolo dal nord, in senso
 * orario, dell'asse Y dell'IFC; `terra` è la quota Z dell'IFC che sta a terra.
 */
export interface Collocazione {
  cx: number;
  cy: number;
  est: number;
  nord: number;
  rotazione: number;
  terra: number;
}
export type Punto = [number, number];

const seni = (gradi: number): [number, number] => [Math.cos((gradi * Math.PI) / 180), Math.sin((gradi * Math.PI) / 180)];

/** Dal punto dell'IFC al piano dei dintorni. */
export function aTerra(c: Collocazione, x: number, y: number): Punto {
  const [k, s] = seni(c.rotazione);
  const [dx, dy] = [x - c.cx, y - c.cy];
  return [c.est + dx * k + dy * s, c.nord - dx * s + dy * k];
}
/** Dal piano dei dintorni all'IFC. */
export function aIfc(c: Collocazione, est: number, nord: number): Punto {
  const [k, s] = seni(c.rotazione);
  const [e, n] = [est - c.est, nord - c.nord];
  return [c.cx + e * k - n * s, c.cy + e * s + n * k];
}

/** Quota a terra quando non è salvata: un piano terra dichiarato, lo zero se il modello lo attraversa, il punto più basso. */
export function quotaTerra(piani: { nome: string; quota: number | null }[], basso: number, alto: number): number {
  const dentro = (z: number) => z >= basso - 1 && z <= alto;
  const p = piani.find((x) => x.quota !== null && dentro(x.quota) && /\bterra\b|\bterreno\b|\bp\.?\s?t\b|\bground\b/i.test(x.nome));
  if (p) return p.quota!;
  return dentro(0) ? 0 : basso;
}

const CELLA = 2;
const FUORI = /^IFC(SITE|SPACE|ZONE|GRID|ANNOTATION|GEOGRAPHICELEMENT|GEOGRAPHICALELEMENT|OPENINGELEMENT|VIRTUALELEMENT)$/i;

/** Impronta in pianta del modello (celle di 2 m dai riquadri degli elementi), per trovare gli edifici che ne prendono il posto. */
export class Impronta {
  readonly #celle = new Set<string>();

  constructor(elementi: Iterable<ElementoIndice>) {
    for (const e of elementi) {
      if (!e.box || FUORI.test(e.classe)) continue;
      const [x0, y0, , x1, y1] = e.box;
      if (![x0, y0, x1, y1].every(Number.isFinite) || x1 - x0 > 400 || y1 - y0 > 400) continue;
      for (let i = Math.floor(x0 / CELLA); i <= Math.floor(x1 / CELLA); i++) {
        for (let j = Math.floor(y0 / CELLA); j <= Math.floor(y1 / CELLA); j++) this.#celle.add(`${i},${j}`);
      }
    }
  }
  /** La sagoma sta in buona parte sotto il modello, o copre buona parte del modello. */
  copre(c: Collocazione, anello: Punto[]): boolean {
    if (!this.#celle.size) return false;
    const xs = anello.map((p) => p[0]), ys = anello.map((p) => p[1]);
    const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
    const passo = Math.max(0.5, Math.min(CELLA, Math.min(x1 - x0, y1 - y0) / 4));
    let punti = 0, sotto = 0;
    for (let x = x0 + passo / 2; x < x1; x += passo) {
      for (let y = y0 + passo / 2; y < y1; y += passo) {
        if (!dentro([x, y], anello)) continue;
        punti++;
        const [a, b] = aIfc(c, x, y);
        if (this.#celle.has(`${Math.floor(a / CELLA)},${Math.floor(b / CELLA)}`)) sotto++;
      }
    }
    return punti > 0 && (sotto / punti > 0.3 || sotto * passo * passo > this.#celle.size * CELLA * CELLA * 0.5);
  }
}
export function dentro(p: Punto, r: Punto[]): boolean {
  let d = false;
  for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    const a = r[i], b = r[j];
    if (a[1] > p[1] !== b[1] > p[1] && p[0] < ((b[0] - a[0]) * (p[1] - a[1])) / (b[1] - a[1]) + a[0]) d = !d;
  }
  return d;
}
