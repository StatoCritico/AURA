/** Geometria del foglio, senza schermo né modello: la usano l'editor, il disegno e il calcolo delle finestre. */
import type { Annotazione, DisegnoFinestra, Finestra, QuotaFoglio, Soggetto, Vec2 } from "./foglio";

/** Dal disegno (metri, y in basso) al foglio (mm). */
export interface Trasformazione {
  mm(p: Vec2): Vec2;
  metri(p: Vec2): Vec2;
  /** mm per metro */
  k: number;
}
/** `ruota` gira il disegno intorno al centro del riquadro (antiorario per chi guarda); il riquadro resta diritto. */
export function trasformaFinestra(f: Finestra, disegno?: Pick<DisegnoFinestra, "riquadro"> | null): Trasformazione {
  const r = disegno?.riquadro;
  const [cx, cy] = f.centro ?? (r ? [(r[0] + r[2]) / 2, (r[1] + r[3]) / 2] : [0, 0]);
  const k = 1000 / f.scala;
  const a = (f.ruota * Math.PI) / 180;
  const c = Math.cos(a), s = Math.sin(a);
  const ox = f.x + f.larga / 2, oy = f.y + f.alta / 2;
  return {
    k,
    mm: ([x, y]) => {
      const u = (x - cx) * k, v = (y - cy) * k;
      return [ox + u * c + v * s, oy - u * s + v * c];
    },
    metri: ([x, y]) => {
      const u = x - ox, v = y - oy;
      return [cx + (u * c - v * s) / k, cy + (u * s + v * c) / k];
    },
  };
}

const LATI = { fronte: "Prospetto fronte", retro: "Prospetto retro", sinistra: "Prospetto sinistro", destra: "Prospetto destro" } as const;
export function titoloSoggetto(s: Soggetto): string {
  switch (s.tipo) {
    case "pianta": return `Pianta ${s.piano}`.trim();
    case "prospetto": return LATI[s.lato];
    case "sezione": return `Sezione ${s.nome}`.trim();
    case "assonometria": return "Assonometria";
    default: return "";
  }
}
export const testoScala = (scala: number): string =>
  `1:${scala.toLocaleString("it-IT", { maximumFractionDigits: 2, useGrouping: false })}`;
/** Titolo sotto la finestra: quello scritto a mano o quello del soggetto. La scala si scrive accanto (`testoScala`). */
export const titoloFinestra = (f: Finestra): string => f.titolo.trim() || titoloSoggetto(f.soggetto);
/** Riga di base del titolo, sotto il riquadro a sinistra, e altezza del carattere (mm). */
export const TITOLO = { sotto: 5, alto: 3.5 } as const;

/** Quota: linee in metri del disegno e testo. Gli sbordi sono in mm sulla carta, uguali a ogni scala. */
export function quotaFoglio(q: QuotaFoglio, k: number): { linee: number[]; testo: Vec2; angolo: number; valore: string; capi: [Vec2, Vec2] } {
  const [ax, ay] = q.a, [bx, by] = q.b;
  const l = Math.hypot(bx - ax, by - ay) || 1;
  const ux = (bx - ax) / l, uy = (by - ay) / l;
  const nx = -uy, ny = ux;
  const d = q.distanza, s = Math.sign(d) || 1, oltre = (1.5 / k) * s;
  const p: Vec2 = [ax + nx * d, ay + ny * d], r: Vec2 = [bx + nx * d, by + ny * d];
  let angolo = Math.atan2(uy, ux);
  if (angolo > Math.PI / 2 + 1e-6 || angolo <= -Math.PI / 2 + 1e-6) angolo += Math.PI;
  return {
    linee: [ax, ay, p[0] + nx * oltre, p[1] + ny * oltre, bx, by, r[0] + nx * oltre, r[1] + ny * oltre, ...p, ...r],
    testo: [(p[0] + r[0]) / 2, (p[1] + r[1]) / 2], angolo, capi: [p, r],
    valore: q.testo || l.toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
  };
}

export type Rettangolo = { x: number; y: number; larga: number; alta: number };
/** Ingombro di un'annotazione in mm (il testo è stimato). Il testo ha l'origine sulla riga di base. */
export function ingombro(a: Annotazione, finestre: Finestra[] = []): Rettangolo {
  switch (a.tipo) {
    case "testo": {
      const righe = a.testo.split("\n");
      const l = a.larga ?? Math.max(...righe.map((r) => r.length), 1) * a.alto * 0.72;
      return { x: a.x, y: a.y - a.alto, larga: l, alta: a.alto * (1.3 + 1.5 * (righe.length - 1)) };
    }
    case "linea": case "freccia": {
      const x = a.punti.map((p) => p[0]), y = a.punti.map((p) => p[1]);
      const x0 = Math.min(...x), y0 = Math.min(...y);
      return { x: x0, y: y0, larga: Math.max(...x) - x0, alta: Math.max(...y) - y0 };
    }
    case "nord": return { x: a.x - a.alto / 2, y: a.y - a.alto / 2, larga: a.alto, alta: a.alto };
    case "scala_grafica": {
      const f = finestre.find((z) => z.id === a.finestra);
      return { x: a.x, y: a.y - 2, larga: 2 * passoScala(f?.scala ?? 100).mm + 8, alta: 7 };
    }
    case "legenda": return { x: a.x, y: a.y, larga: a.larga, alta: 30 };
    case "segnalazione": return { x: a.x - 4, y: a.y - 4, larga: 8, alta: 8 };
    default: return { x: a.x, y: a.y, larga: a.larga, alta: a.alta };
  }
}
/** Passo della scala grafica: due tacche di almeno 12 mm l'una. */
export function passoScala(scala: number): { metri: number; mm: number } {
  const k = 1000 / scala;
  const metri = [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500].find((x) => x * k >= 12) ?? 1000;
  return { metri, mm: metri * k };
}
