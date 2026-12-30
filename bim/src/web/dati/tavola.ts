import type { Quota, Tracciato } from "../adattatore/piante";

export interface Formato {
  nome: string;
  larga: number;
  alta: number;
}
export const FORMATI: Formato[] = [
  { nome: "A4", larga: 297, alta: 210 }, { nome: "A3", larga: 420, alta: 297 }, { nome: "A2", larga: 594, alta: 420 },
  { nome: "A1", larga: 841, alta: 594 }, { nome: "A0", larga: 1189, alta: 841 },
];
export const SCALE = [10, 20, 50, 100, 200, 500, 1000, 2000];
const MARGINE = 10;
const CARTIGLIO = { larga: 120, alta: 30 };

export interface Tavola {
  formato: Formato;
  scala: number;
  tracciato: Tracciato;
  quote: Quota[];
  nascoste: boolean;
  titolo: string;
  sottotitolo: string;
  nota: string;
  data: string;
}

/** Superficie su cui disegnare, in millimetri di carta: la usano sia lo schermo sia il PDF. */
export interface Pittore {
  linea(spessore: number, colore: string, tratteggio?: number[]): void;
  segmenti(s: Float32Array | number[]): void;
  testo(t: string, x: number, y: number, alto: number, o?: { grassetto?: boolean; centro?: boolean; ruota?: number }): void;
  ritaglia(x: number, y: number, l: number, a: number): void;
  finito(): void;
  /** poligono pieno del colore corrente (frecce, scala grafica, legenda) */
  riempi?(punti: number[]): void;
  /** immagine «data:» PNG o JPEG; false se non è ancora pronta */
  immagine?(dati: string, x: number, y: number, l: number, a: number, grigi?: boolean): boolean;
  /** da qui in poi i testi sono in questo carattere, con le maiuscole alte quanto chiesto */
  carattere?(famiglia: string, corpo: number): void;
}

/** La scala più grande che fa stare il disegno nel foglio. */
export function scalaAdatta(t: Tracciato, f: Formato): number {
  const [x1, y1, x2, y2] = t.riquadro;
  const l = f.larga - 2 * MARGINE - 10;
  const a = f.alta - 2 * MARGINE - CARTIGLIO.alta - 10;
  const serve = Math.max(((x2 - x1) * 1000) / l, ((y2 - y1) * 1000) / a);
  return SCALE.find((s) => s >= serve) ?? Math.ceil(serve / 1000) * 1000;
}
/** Da metri del disegno a millimetri del foglio: il disegno è centrato nell'area sopra il cartiglio. */
export function trasformazione(t: Tavola): { k: number; dx: number; dy: number } {
  const [x1, y1, x2, y2] = t.tracciato.riquadro;
  const k = 1000 / t.scala;
  const cx = t.formato.larga / 2;
  const cy = (t.formato.alta - CARTIGLIO.alta) / 2;
  return { k, dx: cx - ((x1 + x2) / 2) * k, dy: cy - ((y1 + y2) / 2) * k };
}

/** Geometria di una quota lineare in metri del disegno. */
export function geometriaQuota(q: Quota): { linee: number[]; testo: { x: number; y: number; angolo: number }; valore: string } {
  const [ax, ay] = q.a;
  const [bx, by] = q.b;
  const l = Math.hypot(bx - ax, by - ay) || 1;
  const ux = (bx - ax) / l, uy = (by - ay) / l;
  const nx = -uy, ny = ux;
  const d = q.distanza;
  const [px, py, qx, qy] = [ax + nx * d, ay + ny * d, bx + nx * d, by + ny * d];
  let angolo = Math.atan2(uy, ux);
  if (angolo > Math.PI / 2 + 1e-6 || angolo <= -Math.PI / 2 + 1e-6) angolo += Math.PI;
  const s = Math.sign(d) || 1;
  return {
    linee: [ax, ay, px + nx * 0.08 * s, py + ny * 0.08 * s, bx, by, qx + nx * 0.08 * s, qy + ny * 0.08 * s, px, py, qx, qy],
    testo: { x: (px + qx) / 2, y: (py + qy) / 2, angolo },
    valore: l.toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
  };
}

export function disegna(t: Tavola, p: Pittore): void {
  const { larga: L, alta: A } = t.formato;
  const { k, dx, dy } = trasformazione(t);
  const mm = (s: Float32Array | number[]) => {
    const r = new Float32Array(s.length);
    for (let i = 0; i < s.length; i += 2) {
      r[i] = s[i] * k + dx;
      r[i + 1] = s[i + 1] * k + dy;
    }
    return r;
  };
  p.ritaglia(MARGINE, MARGINE, L - 2 * MARGINE, A - 2 * MARGINE);
  if (t.nascoste) {
    p.linea(0.1, "#8c939b", [1, 1]);
    p.segmenti(mm(t.tracciato.nascoste));
  }
  p.linea(0.13, "#4a525c");
  p.segmenti(mm(t.tracciato.proiezione));
  p.linea(0.4, "#000000");
  p.segmenti(mm(t.tracciato.sezione));
  p.linea(0.13, "#1f4e79");
  const testoMm = 2.5;
  for (const q of t.quote) {
    const g = geometriaQuota(q);
    p.segmenti(mm(g.linee));
    // stanghette a 45° come nel disegno edile
    const l = mm(g.linee);
    for (const i of [8, 10]) {
      const c = Math.cos(g.testo.angolo + Math.PI / 4), s = Math.sin(g.testo.angolo + Math.PI / 4);
      p.segmenti([l[i] - c * 1.2, l[i + 1] - s * 1.2, l[i] + c * 1.2, l[i + 1] + s * 1.2]);
    }
    const x = g.testo.x * k + dx + Math.sin(g.testo.angolo) * 1;
    const y = g.testo.y * k + dy - Math.cos(g.testo.angolo) * 1;
    p.testo(g.valore, x, y, testoMm, { centro: true, ruota: g.testo.angolo });
  }
  p.finito();

  // squadratura e cartiglio
  p.linea(0.5, "#000000");
  p.segmenti(rettangolo(MARGINE, MARGINE, L - 2 * MARGINE, A - 2 * MARGINE));
  const cx = L - MARGINE - CARTIGLIO.larga;
  const cy = A - MARGINE - CARTIGLIO.alta;
  p.linea(0.3, "#000000");
  p.segmenti([
    ...rettangolo(cx, cy, CARTIGLIO.larga, CARTIGLIO.alta), cx, cy + 18, L - MARGINE, cy + 18, cx + 40, cy + 18, cx + 40, A - MARGINE,
    cx + 80, cy + 18, cx + 80, A - MARGINE,
  ]);
  const corto = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
  p.testo(corto(t.titolo, 46), cx + 3, cy + 7, 4.2, { grassetto: true });
  p.testo(corto(t.sottotitolo, 66), cx + 3, cy + 13.5, 3);
  const cella = (x: number, nome: string, v: string) => {
    p.testo(nome, x + 3, cy + 22, 2);
    p.testo(v, x + 3, cy + 27, 3, { grassetto: true });
  };
  cella(cx, "SCALA", `1:${t.scala}`);
  cella(cx + 40, "FORMATO", t.formato.nome);
  cella(cx + 80, "DATA", t.data);
  p.testo(corto(t.nota, 110), MARGINE + 3, A - MARGINE - 3, 2.2);
  // scala grafica
  const passo = [0.5, 1, 2, 5, 10, 20, 50].find((x) => x * k >= 12) ?? 100;
  const sx = MARGINE + 5, sy = A - MARGINE - 12;
  const l = passo * k;
  p.linea(0.25, "#000000");
  p.segmenti([sx, sy, sx + 2 * l, sy, sx, sy - 1.5, sx, sy, sx + l, sy - 1.5, sx + l, sy, sx + 2 * l, sy - 1.5, sx + 2 * l, sy]);
  const n = (v: number) => v.toLocaleString("it-IT");
  p.testo("0", sx, sy + 3, 2.2, { centro: true });
  p.testo(n(passo), sx + l, sy + 3, 2.2, { centro: true });
  p.testo(`${n(2 * passo)} m`, sx + 2 * l, sy + 3, 2.2, { centro: true });
}
const rettangolo = (x: number, y: number, l: number, a: number) =>
  [x, y, x + l, y, x + l, y, x + l, y + a, x + l, y + a, x, y + a, x, y + a, x, y];

export class PittoreCanvas implements Pittore {
  /** immagini già lette, per tutte le tele; [suImmagine] avvisa quando ne arriva una: chi disegna ridisegna */
  static readonly immagini = new Map<string, HTMLImageElement | null>();
  static suImmagine: (() => void) | null = null;
  #famiglia = "Helvetica, Arial, sans-serif";
  #corpo = 1.38;
  constructor(private readonly g: CanvasRenderingContext2D, private readonly k: number) {}
  linea(spessore: number, colore: string, tratteggio: number[] = []): void {
    // sullo schermo una linea sottile resta visibile anche da lontano
    this.g.lineWidth = Math.max(spessore, 0.6 / this.k);
    this.g.strokeStyle = this.g.fillStyle = colore;
    this.g.setLineDash(tratteggio);
  }
  segmenti(s: Float32Array | number[]): void {
    this.g.beginPath();
    for (let i = 0; i + 3 < s.length; i += 4) {
      this.g.moveTo(s[i], s[i + 1]);
      this.g.lineTo(s[i + 2], s[i + 3]);
    }
    this.g.stroke();
  }
  testo(t: string, x: number, y: number, alto: number, o: { grassetto?: boolean; centro?: boolean; ruota?: number } = {}): void {
    const { g } = this;
    g.save();
    g.translate(x, y);
    if (o.ruota) g.rotate(o.ruota);
    // i caratteri sotto il pixel si arrotondano male: si disegna in grande e si rimpicciolisce
    g.scale(alto / 100, alto / 100);
    g.font = `${o.grassetto ? "bold " : ""}${100 * this.#corpo}px ${this.#famiglia}`;
    g.textAlign = o.centro ? "center" : "left";
    g.fillText(t, 0, 0);
    g.restore();
  }
  ritaglia(x: number, y: number, l: number, a: number): void {
    this.g.save();
    this.g.beginPath();
    this.g.rect(x, y, l, a);
    this.g.clip();
  }
  finito(): void {
    this.g.restore();
  }
  carattere(famiglia: string, corpo: number): void {
    this.#famiglia = famiglia;
    this.#corpo = corpo;
  }
  riempi(p: number[]): void {
    this.g.beginPath();
    for (let i = 0; i + 1 < p.length; i += 2) this.g.lineTo(p[i], p[i + 1]);
    this.g.closePath();
    this.g.fill();
  }
  immagine(dati: string, x: number, y: number, l: number, a: number, grigi = false): boolean {
    const m = PittoreCanvas.immagini;
    const i = m.get(dati);
    if (i === undefined) {
      m.set(dati, null);
      const nuova = new Image();
      nuova.onload = () => { m.set(dati, nuova); PittoreCanvas.suImmagine?.(); };
      nuova.src = dati;
    }
    if (!i) return false;
    this.g.save();
    if (grigi) this.g.filter = "grayscale(1)";
    this.g.drawImage(i, x, y, l, a);
    this.g.restore();
    return true;
  }
}

/** PDF vettoriale di una pagina, scritto qui: niente librerie in più e linee nitide a ogni ingrandimento. */
export class PittorePdf implements Pittore {
  #o: string[] = [];
  readonly #k = 72 / 25.4;
  constructor(private readonly f: Formato) {}
  #n = (v: number) => (Math.round(v * 100) / 100).toString();
  #x = (v: number) => this.#n(v * this.#k);
  #y = (v: number) => this.#n((this.f.alta - v) * this.#k);
  linea(spessore: number, colore: string, tratteggio: number[] = []): void {
    const c = [1, 3, 5].map((i) => (parseInt(colore.slice(i, i + 2), 16) / 255).toFixed(3)).join(" ");
    this.#o.push(`${this.#n(spessore * this.#k)} w ${c} RG ${c} rg [${tratteggio.map((x) => this.#n(x * this.#k)).join(" ")}] 0 d 1 J`);
  }
  segmenti(s: Float32Array | number[]): void {
    for (let i = 0; i + 3 < s.length; i += 4) {
      this.#o.push(`${this.#x(s[i])} ${this.#y(s[i + 1])} m ${this.#x(s[i + 2])} ${this.#y(s[i + 3])} l`);
      if (i % 2000 === 1996) this.#o.push("S");
    }
    this.#o.push("S");
  }
  testo(t: string, x: number, y: number, alto: number, o: { grassetto?: boolean; centro?: boolean; ruota?: number } = {}): void {
    const corpo = alto * 1.38;
    let px = x, py = y;
    const a = -(o.ruota ?? 0);
    if (o.centro) {
      const meta = (larghezza(t) * corpo) / 2;
      px -= Math.cos(a) * meta;
      py += Math.sin(a) * meta;
    }
    const c = Math.cos(a).toFixed(5), s = Math.sin(a).toFixed(5), ms = (-Math.sin(a)).toFixed(5);
    this.#o.push(`BT /${o.grassetto ? "F2" : "F1"} ${this.#n(corpo * this.#k)} Tf ${c} ${s} ${ms} ${c} ${this.#x(px)} ${this.#y(py)} Tm (${winAnsi(t)}) Tj ET`);
  }
  ritaglia(x: number, y: number, l: number, a: number): void {
    this.#o.push(`q ${this.#x(x)} ${this.#y(y + a)} ${this.#n(l * this.#k)} ${this.#n(a * this.#k)} re W n`);
  }
  finito(): void {
    this.#o.push("Q");
  }
  async file(titolo: string): Promise<Blob> {
    const flusso = byte(this.#o.join("\n"));
    const stretto = new Uint8Array(await new Response(
      new Blob([flusso as BlobPart]).stream().pipeThrough(new CompressionStream("deflate"))).arrayBuffer());
    const pezzi: Uint8Array[] = [];
    const posti: number[] = [];
    let p = 0;
    const scrivi = (x: string | Uint8Array) => {
      const b = typeof x === "string" ? byte(x) : x;
      pezzi.push(b);
      p += b.length;
    };
    const oggetto = (n: number, corpo: string | (() => void)) => {
      posti[n] = p;
      scrivi(`${n} 0 obj\n`);
      if (typeof corpo === "string") scrivi(corpo);
      else corpo();
      scrivi("\nendobj\n");
    };
    scrivi("%PDF-1.4\n%\u00e2\u00e3\u00cf\u00d3\n");
    oggetto(1, "<< /Type /Catalog /Pages 2 0 R >>");
    oggetto(2, "<< /Type /Pages /Kids [3 0 R] /Count 1 >>");
    oggetto(3, `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${this.#n(this.f.larga * this.#k)} ${this.#n(this.f.alta * this.#k)}] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>`);
    oggetto(4, () => {
      scrivi(`<< /Length ${stretto.length} /Filter /FlateDecode >>\nstream\n`);
      scrivi(stretto);
      scrivi("\nendstream");
    });
    oggetto(5, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>");
    oggetto(6, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>");
    oggetto(7, `<< /Title (${winAnsi(titolo.replace(/[–—]/g, "-"))}) /Producer (AURA) >>`);
    const indice = p;
    scrivi(`xref\n0 8\n0000000000 65535 f \n${[1, 2, 3, 4, 5, 6, 7].map((n) => `${String(posti[n]).padStart(10, "0")} 00000 n \n`).join("")}`);
    scrivi(`trailer\n<< /Size 8 /Root 1 0 R /Info 7 0 R >>\nstartxref\n${indice}\n%%EOF\n`);
    return new Blob(pezzi as BlobPart[], { type: "application/pdf" });
  }
}
const byte = (s: string): Uint8Array => Uint8Array.from(s, (c) => c.charCodeAt(0) & 255);
const SPECIALI: Record<string, number> = { "€": 128, "…": 133, "–": 150, "—": 151, "‘": 145, "’": 146, "“": 147, "”": 148, "•": 149 };
const winAnsi = (s: string): string => [...s].map((c) => {
  const n = SPECIALI[c] ?? c.charCodeAt(0);
  const x = n > 255 ? "?" : String.fromCharCode(n);
  return "()\\".includes(x) ? `\\${x}` : x;
}).join("");
/** Larghezza media di Helvetica in rapporto al corpo: qui si centrano solo numeri. */
const larghezza = (s: string): number => [...s].reduce((n, c) => n + (c === "," || c === "." || c === " " ? 0.278 : 0.556), 0);
