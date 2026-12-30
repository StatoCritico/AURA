/**
 * Allineamento di una nuvola di punti al modello, in coordinate dell'IFC (metri, Z in alto):
 *   p_modello = Rz(rotazione) · (p_file − perno) + perno + traslazione
 * Le stesse formule di common/bim/nuvole.py: qui servono all'anteprima, il risultato salvato lo calcola il server.
 */
export type Terna = [number, number, number];
export interface Coppia {
  nuvola: Terna;
  modello: Terna;
}
export interface Allineamento {
  modo: "mano" | "punti";
  rotazione: number;
  perno: Terna;
  traslazione: Terna;
  coppie?: Coppia[];
  scarti_mm?: number[];
  errore_mm?: number;
}

export function applica(a: Allineamento | null | undefined, p: readonly number[]): Terna {
  if (!a) return [p[0], p[1], p[2]];
  const r = (a.rotazione * Math.PI) / 180;
  const [c, s] = [Math.cos(r), Math.sin(r)];
  const [x, y] = [p[0] - a.perno[0], p[1] - a.perno[1]];
  return [c * x - s * y + a.perno[0] + a.traslazione[0], s * x + c * y + a.perno[1] + a.traslazione[1], p[2] + a.traslazione[2]];
}

/** Minimi quadrati con la sola rotazione attorno a Z; null se i punti non bastano a trovarla. */
export function allinea(coppie: readonly Coppia[]): Allineamento | null {
  const n = coppie.length;
  if (n < 2) return null;
  const media = (l: Terna[]): Terna => [0, 1, 2].map((k) => l.reduce((s, p) => s + p[k], 0) / n) as Terna;
  const g = media(coppie.map((c) => c.nuvola));
  const h = media(coppie.map((c) => c.modello));
  let [seno, coseno, largo] = [0, 0, 0];
  for (const { nuvola: p, modello: q } of coppie) {
    const [x, y, u, v] = [p[0] - g[0], p[1] - g[1], q[0] - h[0], q[1] - h[1]];
    coseno += x * u + y * v;
    seno += x * v - y * u;
    largo = Math.max(largo, Math.hypot(x, y), Math.hypot(u, v));
  }
  if (largo < 0.05 || Math.hypot(seno, coseno) < 1e-9) return null;
  const a: Allineamento = {
    modo: "punti", rotazione: (Math.atan2(seno, coseno) * 180) / Math.PI, perno: g,
    traslazione: [h[0] - g[0], h[1] - g[1], h[2] - g[2]], coppie: [...coppie],
  };
  const scarti = coppie.map((c) => 1000 * Math.hypot(...applica(a, c.nuvola).map((v, k) => v - c.modello[k])));
  a.scarti_mm = scarti;
  a.errore_mm = Math.sqrt(scarti.reduce((s, x) => s + x * x, 0) / n);
  return a;
}
