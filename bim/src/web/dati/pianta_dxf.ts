/**
 * Pianta DXF sotto il modello: lettura di `disegno.bin` e conti della posizione. Formato e formule sono quelli di common/bim/piante.py:
 *   q = traslazione + scala · R(rotazione) · k · p      (p nell'unità del disegno, k metri per unità, q metri nell'IFC)
 * I conti servono all'anteprima; il risultato salvato lo calcola il server.
 */
export type Punto = [number, number];

export interface LayerPianta {
  nome: string;
  colore: string;
  spento: boolean;
  linee: number;
  testi: number;
  da_punto: number;
  da_linea: number;
  punti: number;
}
export interface TestoPianta {
  t: string;
  x: number;
  y: number;
  /** altezza (unità del disegno) e rotazione (gradi) */
  h: number;
  r: number;
  /** posto del layer */
  l: number;
}
export interface TestataPianta {
  origine: Punto;
  riquadro: [number, number, number, number];
  layer: LayerPianta[];
  punti: number;
  linee: number;
  testi: TestoPianta[];
}
export interface DisegnoPianta {
  testata: TestataPianta;
  /** x, y riferiti all'origine */
  punti: Float32Array;
  lunghezze: Uint32Array;
}
export interface PosizionePianta {
  rotazione: number;
  scala: number;
  scala_trovata: number;
  traslazione: Punto;
  disegno?: Punto[];
  modello?: Punto[];
  tieni_scala?: boolean;
}
export const UNITA: Record<string, number> = { mm: 0.001, cm: 0.01, dm: 0.1, m: 1, in: 0.0254, ft: 0.3048 };
export const NOMI_UNITA: Record<string, string> = { mm: "millimetri", cm: "centimetri", dm: "decimetri", m: "metri", in: "pollici", ft: "piedi" };
const FIRMA = "AURAPDX1";

export function leggiPianta(dati: ArrayBuffer): DisegnoPianta {
  const v = new DataView(dati);
  if (dati.byteLength < 12 || new TextDecoder("latin1").decode(new Uint8Array(dati, 0, 8)) !== FIRMA) throw new Error("il disegno non è leggibile: usare «Leggi di nuovo»");
  const n = v.getUint32(8, true);
  const testata = JSON.parse(new TextDecoder().decode(new Uint8Array(dati, 12, n))) as TestataPianta;
  const da = 12 + n + ((4 - (n % 4)) % 4);
  if (dati.byteLength !== da + testata.punti * 8 + testata.linee * 4) throw new Error("il disegno è arrivato a metà: riprovare");
  return { testata, punti: new Float32Array(dati, da, testata.punti * 2), lunghezze: new Uint32Array(dati, da + testata.punti * 8, testata.linee) };
}

/** Coppie di indici dei tratti di un layer, per disegnarli tutti insieme. */
export function tratti(d: DisegnoPianta, l: LayerPianta): Uint32Array {
  const r = new Uint32Array(Math.max(0, (l.punti - l.linee) * 2));
  let p = l.da_punto;
  let k = 0;
  for (let i = l.da_linea; i < l.da_linea + l.linee; i++) {
    for (let j = 1; j < d.lunghezze[i]; j++) {
      r[k++] = p + j - 1;
      r[k++] = p + j;
    }
    p += d.lunghezze[i];
  }
  return r;
}

/** Il vertice (o il punto di un tratto) più vicino a [q] entro [raggio], fra i layer accesi; coordinate riferite all'origine. */
export function aggancia(d: DisegnoPianta, q: Punto, raggio: number, spento: (l: number) => boolean): Punto | null {
  let vertice: Punto | null = null, sul: Punto | null = null;
  let dv = raggio * raggio, ds = dv;
  const p = d.punti;
  d.testata.layer.forEach((l, k) => {
    if (spento(k)) return;
    let i = l.da_punto;
    for (let n = l.da_linea; n < l.da_linea + l.linee; n++) {
      for (let j = 0; j < d.lunghezze[n]; j++, i++) {
        const [x, y] = [p[2 * i] - q[0], p[2 * i + 1] - q[1]];
        const e = x * x + y * y;
        if (e < dv) [vertice, dv] = [[p[2 * i], p[2 * i + 1]], e];
        if (!j) continue;
        const [ax, ay] = [p[2 * i - 2] - q[0], p[2 * i - 1] - q[1]];
        const [bx, by] = [x - ax, y - ay];
        const t = Math.max(0, Math.min(1, -(ax * bx + ay * by) / (bx * bx + by * by || 1)));
        const [cx, cy] = [ax + t * bx, ay + t * by];
        const f = cx * cx + cy * cy;
        if (f < ds) [sul, ds] = [[cx + q[0], cy + q[1]], f];
      }
    }
  });
  return vertice ?? sul; // un vertice vicino vince sul tratto, anche se è un po' più lontano
}

export function applica(a: PosizionePianta | null | undefined, p: Punto, k: number): Punto {
  const [x, y] = [p[0] * k, p[1] * k];
  if (!a) return [x, y];
  const r = (a.rotazione * Math.PI) / 180;
  const [c, s] = [Math.cos(r) * a.scala, Math.sin(r) * a.scala];
  return [c * x - s * y + a.traslazione[0], s * x + c * y + a.traslazione[1]];
}

/** null se i punti sono troppo vicini. */
export function duePunti(disegno: Punto[], modello: Punto[], k: number, tieni = false): PosizionePianta | null {
  const [[ax, ay], [bx, by]] = disegno.map(([x, y]) => [x * k, y * k]);
  const [[cx, cy], [dx, dy]] = modello;
  const prima = Math.hypot(bx - ax, by - ay), dopo = Math.hypot(dx - cx, dy - cy);
  if (prima < 1e-6 || dopo < 0.05) return null;
  const trovata = dopo / prima;
  const angolo = Math.atan2(dy - cy, dx - cx) - Math.atan2(by - ay, bx - ax);
  const scala = tieni ? 1 : trovata;
  const [c, s] = [Math.cos(angolo) * scala, Math.sin(angolo) * scala];
  const [mx, my] = [(ax + bx) / 2, (ay + by) / 2];
  const gradi = (angolo * 180) / Math.PI;
  return {
    rotazione: ((((gradi + 180) % 360) + 360) % 360) - 180, scala, scala_trovata: trovata,
    traslazione: [(cx + dx) / 2 - (c * mx - s * my), (cy + dy) / 2 - (s * mx + c * my)], disegno, modello, tieni_scala: tieni,
  };
}

/** Il colore di un layer che si vede sullo sfondo: il bianco del CAD su sfondo chiaro diventa scuro, e il contrario. */
export function coloreVisibile(colore: string, scuro: boolean): string {
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(colore.slice(i, i + 2), 16));
  const luce = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  if (!scuro && luce > 0.85) return "#1f2328";
  if (scuro && luce < 0.15) return "#e6e8ec";
  return colore;
}
