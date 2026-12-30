import type { Disegni, DisegnoFinestra, Finestra, Foglio, Vec2 } from "../dati/foglio";
import { type Contorno, disegnaFoglio } from "../dati/foglio_disegno";
import { ingombro, quotaFoglio, type Rettangolo, trasformaFinestra } from "../dati/foglio_geometria";
import {
  aggancia, type Agganci, conAnnotazione, conFinestra, type Guida, lineeAggancio, type Maniglia, SCALE_FINESTRA, sposta, tira, trova,
} from "../dati/foglio_modifica";
import { PittoreCanvas } from "../dati/tavola";
import { h } from "../ui/dom";

export type Strumento =
  | "scegli" | "testo" | "linea" | "freccia" | "rettangolo" | "nuvola" | "nord" | "scala_grafica" | "legenda" | "segnalazione"
  | "quota" | "sezione" | "dettaglio";
/** Ciò che la tela chiede al pannello. */
export interface Ospite {
  foglio(): Foglio | null;
  modificabile(): boolean;
  disegno(f: Finestra): DisegnoFinestra | null;
  /** che cosa sta succedendo a una finestra senza disegno pronto */
  stato(f: Finestra): { testo: string; errore: boolean } | null;
  contorno(): Contorno;
  /** segnalazioni della tavola non ancora appuntate nel foglio */
  segnalazioni(): { id: string; numero: number; x: number; y: number }[];
  cambia(f: Foglio, unione?: string): void;
  fineCambio(): void;
  sceltaCambiata(): void;
  /** strumento finito: punti in mm, oppure in metri del disegno per quota e sezione */
  fatto(s: Strumento, punti: Vec2[], finestra: Finestra | null): void;
  apriSegnalazione(id: string): void;
  comando(c: "annulla" | "ripeti" | "copia" | "taglia" | "incolla" | "duplica" | "togli" | "tutto" | "salva"): void;
}

const RIGHELLO = 20;
const CURSORI: Record<Maniglia, string> = { no: "nwse-resize", se: "nwse-resize", ne: "nesw-resize", so: "nesw-resize", n: "ns-resize", s: "ns-resize", e: "ew-resize", o: "ew-resize" };
const AZZURRO = "#1a73e8", ARANCIO = "#e8710a", ROSSO = "#d03238";
/** punti che servono a ogni strumento */
const PUNTI: Record<Strumento, number> = {
  scegli: 0, testo: 1, nord: 1, scala_grafica: 1, legenda: 1, segnalazione: 1, linea: 2, freccia: 2, rettangolo: 2, nuvola: 2, dettaglio: 2, sezione: 2, quota: 3,
};
const NELLA_FINESTRA = new Set<Strumento>(["quota", "sezione", "dettaglio"]);
type Gesto =
  | { tipo: "scorri" }
  | { tipo: "sposta"; da: Vec2; partenza: Foglio; mosso: boolean }
  | { tipo: "tira"; da: Vec2; maniglia: Maniglia; id: string; partenza: Foglio; prima: Rettangolo }
  | { tipo: "contenuto"; da: Vec2; partenza: Foglio }
  | { tipo: "area"; da: Vec2; a: Vec2 }
  | { tipo: "strumento" };

/** Il foglio sullo schermo: due tele, sotto il disegno, sopra righelli, maniglie e guide. */
export class TelaCarta {
  readonly elemento: HTMLElement;
  scelti = new Set<string>();
  /** finestra in cui si è entrati */
  dentro: string | null = null;
  strumento: Strumento = "scegli";
  griglia = false;
  passo = 5;
  oggetti = true;
  /** anteprima di stampa: spessori veri, niente righelli, maniglie e segni dell'editor */
  anteprima = false;

  #sotto = h("canvas", { "aria-hidden": "true" });
  #sopra = h("canvas", { tabindex: "0", role: "application",
    "aria-label": "Foglio. Frecce per spostare gli oggetti scelti, più e meno per ingrandire, Invio per entrare in una finestra, Esc per uscire." });
  #vista = { k: 0, x: 0, y: 0 };
  #disegnata = { k: 1, x: 0, y: 0 };
  #durata = 0;
  #sporca = true;
  #prossimo = 0;
  #attesa: ReturnType<typeof setTimeout> | undefined;
  #dita = new Map<number, { x: number; y: number }>();
  #gesto: Gesto | null = null;
  #distanza = 0;
  #pinzato = false;
  #guide: Guida[] = [];
  #punti: Vec2[] = [];
  #finestraStrumento: string | null = null;
  #mouse: Vec2 | null = null;
  #spazio = false;
  #ultimo = { x: 0, y: 0 };

  constructor(private readonly o: Ospite) {
    this.elemento = h("div", { class: "carta-tela" }, this.#sotto, this.#sopra);
    new ResizeObserver(() => this.ridisegna()).observe(this.elemento);
    this.#eventi();
  }
  fuoco(): void {
    this.#sopra.focus({ preventScroll: true });
  }
  usa(s: Strumento): void {
    this.strumento = s;
    this.#punti = [];
    this.#finestraStrumento = null;
    this.#sopra.style.cursor = s === "scegli" ? "" : "crosshair";
    this.#presto();
  }
  get puntiPresi(): number {
    return this.#punti.length;
  }
  get ingrandimento(): number {
    // a 96 punti per pollice, come misura del browser
    return this.#vista.k / (96 / 25.4);
  }
  adatta(): void {
    this.#vista.k = 0;
    this.ridisegna();
  }
  zoom(f: number): void {
    this.#zoom(this.elemento.clientWidth / 2, this.elemento.clientHeight / 2, f);
  }
  /** Porta in vista un punto del foglio (mm). */
  centra([x, y]: Vec2): void {
    this.#vista.x = this.elemento.clientWidth / 2 - x * this.#vista.k;
    this.#vista.y = this.elemento.clientHeight / 2 - y * this.#vista.k;
    this.ridisegna();
  }
  entra(id: string | null): void {
    this.dentro = id;
    if (id) this.scelti = new Set([id]);
    this.o.sceltaCambiata();
    this.#presto();
  }
  /** Punto del foglio al centro di ciò che si vede. */
  centro(): Vec2 {
    return this.#mm(this.elemento.clientWidth / 2, this.elemento.clientHeight / 2);
  }

  // ---- disegno ----------------------------------------------------------------------------------
  /** Il foglio è cambiato. */
  ridisegna(): void {
    this.#sporca = true;
    this.#presto();
  }
  #presto(): void {
    if (this.#prossimo) return;
    this.#prossimo = requestAnimationFrame(() => {
      this.#prossimo = 0;
      this.#disegna();
    });
  }
  #disegna(): void {
    const f = this.o.foglio();
    const l = this.elemento.clientWidth, a = this.elemento.clientHeight;
    if (!f || !l || !a) return;
    const r = Math.min(2, devicePixelRatio || 1);
    for (const t of [this.#sotto, this.#sopra]) {
      if (t.width !== Math.round(l * r) || t.height !== Math.round(a * r)) {
        t.width = Math.round(l * r);
        t.height = Math.round(a * r);
        this.#sporca = true;
      }
    }
    if (!this.#vista.k) {
      const b = this.anteprima ? 12 : RIGHELLO + 12;
      const k = Math.max(0.02, Math.min((l - b - 12) / f.carta.larga, (a - b - 12) / f.carta.alta));
      this.#vista = { k, x: b + (l - b - 12 - f.carta.larga * k) / 2, y: b + (a - b - 12 - f.carta.alta * k) / 2 };
      this.#sporca = true;
    }
    const v = this.#vista, d = this.#disegnata;
    // mentre ci si muove un foglio pesante scorre come immagine e si ridisegna quando ci si ferma
    if (this.#sporca && (this.#durata < 40 || !this.#gesto)) this.#fondo(f, r);
    else if (v.k !== d.k || v.x !== d.x || v.y !== d.y || this.#sporca) {
      const s = v.k / d.k;
      this.#sotto.style.transform = `translate(${v.x - d.x * s}px, ${v.y - d.y * s}px) scale(${s})`;
      clearTimeout(this.#attesa);
      if (this.#durata < 25) this.#fondo(f, r);
      else this.#attesa = setTimeout(() => this.ridisegna(), 90);
    }
    this.#segni(f, r, l, a);
  }
  #fondo(f: Foglio, r: number): void {
    const t0 = performance.now();
    this.#sporca = false;
    const { k, x, y } = this.#vista;
    this.#disegnata = { k, x, y };
    this.#sotto.style.transform = "";
    const g = this.#sotto.getContext("2d")!;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, this.#sotto.width, this.#sotto.height);
    g.setTransform(r * k, 0, 0, r * k, r * x, r * y);
    g.fillStyle = "#fff";
    g.shadowColor = "rgba(0,0,0,.35)";
    g.shadowBlur = 10 * r;
    g.fillRect(0, 0, f.carta.larga, f.carta.alta);
    g.shadowColor = "transparent";
    g.shadowBlur = 0;
    g.save();
    g.beginPath();
    g.rect(0, 0, f.carta.larga, f.carta.alta);
    g.clip();
    const disegni: Disegni = new Map();
    for (const z of f.finestre) {
      const d = this.o.disegno(z);
      if (d) disegni.set(z.id, d);
    }
    // con un ingrandimento molto grande il minimo di 0,6 pixel sparisce da sé: così l'anteprima mostra gli spessori veri
    disegnaFoglio(f, disegni, this.o.contorno(), new PittoreCanvas(g, this.anteprima ? 1000 : k));
    g.restore();
    this.#durata = performance.now() - t0;
  }
  #segni(f: Foglio, r: number, l: number, a: number): void {
    const g = this.#sopra.getContext("2d")!;
    g.setTransform(1, 0, 0, 1, 0, 0);
    g.clearRect(0, 0, this.#sopra.width, this.#sopra.height);
    g.setTransform(r, 0, 0, r, 0, 0);
    if (this.anteprima) return;
    const { k, x: vx, y: vy } = this.#vista;
    const X = (m: number) => vx + m * k, Y = (m: number) => vy + m * k;
    const rett = (q: Rettangolo) => g.strokeRect(X(q.x), Y(q.y), q.larga * k, q.alta * k);
    g.font = "11px Roboto, system-ui, sans-serif";

    if (this.griglia && this.passo * k >= 5) {
      g.fillStyle = "rgba(30,80,140,.35)";
      for (let x = 0; x <= f.carta.larga; x += this.passo) {
        if (X(x) < 0 || X(x) > l) continue;
        for (let y = 0; y <= f.carta.alta; y += this.passo) if (Y(y) > 0 && Y(y) < a) g.fillRect(X(x) - 0.5, Y(y) - 0.5, 1, 1);
      }
    }
    // finestre senza cornice: si vede dove sono solo mentre si lavora
    g.lineWidth = 1;
    for (const z of f.finestre) {
      if (!z.cornice || this.scelti.has(z.id)) {
        g.strokeStyle = "rgba(26,115,232,.45)";
        g.setLineDash([4, 3]);
        rett(z);
      }
      const s = this.o.stato(z);
      if (s) {
        g.setLineDash([]);
        const vuota = !this.o.disegno(z);
        g.fillStyle = vuota ? "rgba(240,244,250,.92)" : "rgba(255,255,255,.85)";
        if (vuota) g.fillRect(X(z.x) + 1, Y(z.y) + 1, z.larga * k - 2, z.alta * k - 2);
        else g.fillRect(X(z.x) + 1, Y(z.y) + 1, Math.min(z.larga * k - 2, g.measureText(s.testo).width + 12), 20);
        g.save();
        g.beginPath();
        g.rect(X(z.x), Y(z.y), z.larga * k, z.alta * k);
        g.clip();
        g.fillStyle = s.errore ? "#ba1a1a" : "#35618e";
        righe(g, s.testo, z.larga * k - 12).forEach((t, i) => g.fillText(t, X(z.x) + 6, Y(z.y) + 15 + i * 14));
        g.restore();
      }
    }
    // segnalazioni della tavola che non sono fra le annotazioni
    for (const s of this.o.segnalazioni()) {
      g.setLineDash([]);
      g.fillStyle = "#fff";
      g.strokeStyle = ROSSO;
      g.lineWidth = 1.5;
      g.beginPath();
      g.arc(X(s.x), Y(s.y), 9, 0, 7);
      g.fill();
      g.stroke();
      g.fillStyle = ROSSO;
      g.textAlign = "center";
      g.fillText(String(s.numero), X(s.x), Y(s.y) + 4);
      g.textAlign = "left";
    }
    // scelta
    g.setLineDash([]);
    const tutti = [...f.finestre, ...f.annotazioni];
    for (const id of this.scelti) {
      const o = tutti.find((q) => q.id === id);
      if (!o) continue;
      const q = "soggetto" in o ? o : ingombro(o, f.finestre);
      const interno = this.dentro === id;
      g.strokeStyle = interno ? ARANCIO : AZZURRO;
      g.lineWidth = interno ? 3 : 1.5;
      rett(q);
    }
    const m = this.#conManiglie(f);
    if (m) {
      g.fillStyle = "#fff";
      g.strokeStyle = AZZURRO;
      g.lineWidth = 1.5;
      for (const [, [px, py]] of maniglie(m.r)) {
        g.beginPath();
        g.rect(X(px) - 4, Y(py) - 4, 8, 8);
        g.fill();
        g.stroke();
      }
    }
    g.lineWidth = 1;
    g.strokeStyle = "#d81b9a";
    for (const q of this.#guide) {
      g.beginPath();
      if (q.asse === "x") { g.moveTo(X(q.valore), 0); g.lineTo(X(q.valore), a); }
      else { g.moveTo(0, Y(q.valore)); g.lineTo(l, Y(q.valore)); }
      g.stroke();
    }
    if (this.#gesto?.tipo === "area") {
      const q = daPunti(this.#gesto.da, this.#gesto.a);
      g.fillStyle = "rgba(26,115,232,.12)";
      g.strokeStyle = AZZURRO;
      g.fillRect(X(q.x), Y(q.y), q.larga * k, q.alta * k);
      rett(q);
    }
    this.#inCorso(g, f, X, Y);
    this.#righelli(g, f, l, a);
  }
  /** Ciò che lo strumento sta tracciando. */
  #inCorso(g: CanvasRenderingContext2D, f: Foglio, X: (v: number) => number, Y: (v: number) => number): void {
    if (this.strumento === "scegli" || !this.#mouse) return;
    const z = f.finestre.find((q) => q.id === this.#finestraStrumento);
    const t = z && this.strumento !== "dettaglio" ? trasformaFinestra(z, this.o.disegno(z)) : null;
    const mm = (p: Vec2): Vec2 => (t ? t.mm(p) : p);
    g.strokeStyle = g.fillStyle = ROSSO;
    g.lineWidth = 1.5;
    g.setLineDash([]);
    const linea = (p: Vec2, q: Vec2) => {
      g.beginPath();
      g.moveTo(X(p[0]), Y(p[1]));
      g.lineTo(X(q[0]), Y(q[1]));
      g.stroke();
    };
    const ora = this.#mouse;
    const [a, b] = this.#punti;
    if (this.strumento === "quota" && a && b && t) {
      const q = quotaFoglio({ id: "", a, b, distanza: distanzaQuota(a, b, ora) }, t.k);
      for (let i = 0; i < q.linee.length; i += 4) linea(mm([q.linee[i], q.linee[i + 1]]), mm([q.linee[i + 2], q.linee[i + 3]]));
      const [x, y] = mm(q.testo);
      g.fillText(q.valore, X(x) + 6, Y(y) - 6);
      return;
    }
    const [x, y] = mm(ora);
    g.strokeRect(X(x) - 4, Y(y) - 4, 8, 8);
    if (!a) return;
    if (this.strumento === "rettangolo" || this.strumento === "nuvola" || this.strumento === "dettaglio") {
      const q = daPunti(a, ora);
      g.strokeRect(X(q.x), Y(q.y), X(q.larga) - X(0), Y(q.alta) - Y(0));
      return;
    }
    linea(mm(a), [x, y]);
    const lungo = Math.hypot(ora[0] - a[0], ora[1] - a[1]);
    g.fillText(`${lungo.toLocaleString("it-IT", { maximumFractionDigits: t ? 2 : 1 })} ${t ? "m" : "mm"}`, X(x) + 10, Y(y) - 8);
    if (this.strumento === "sezione" && lungo) {
      // freccia del verso di vista: chi guarda ha il primo punto a sinistra
      const [p, q] = [mm(a), [x, y] as Vec2];
      const c: Vec2 = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2], d = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
      const n: Vec2 = [(q[1] - p[1]) / d, -(q[0] - p[0]) / d], e: Vec2 = [c[0] + n[0] * 8, c[1] + n[1] * 8];
      linea(c, e);
      const w = Math.atan2(n[1], n[0]);
      for (const s of [-0.5, 0.5]) linea(e, [e[0] - 3 * Math.cos(w + s), e[1] - 3 * Math.sin(w + s)]);
    }
  }
  #righelli(g: CanvasRenderingContext2D, f: Foglio, l: number, a: number): void {
    const stile = getComputedStyle(this.elemento);
    const { k, x: vx, y: vy } = this.#vista;
    const passo = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((p) => p * k >= 45) ?? 2000;
    const fine = passo / (String(passo).startsWith("2") ? 4 : 5);
    g.setLineDash([]);
    g.fillStyle = stile.getPropertyValue("--contenitore");
    g.fillRect(0, 0, l, RIGHELLO);
    g.fillRect(0, 0, RIGHELLO, a);
    g.strokeStyle = g.fillStyle = stile.getPropertyValue("--testo-2");
    g.lineWidth = 1;
    g.font = "10px Roboto, system-ui, sans-serif";
    g.beginPath();
    const tacche = (inizio: number, lungo: number, orizz: boolean) => {
      const massimo = orizz ? f.carta.larga : f.carta.alta;
      const da = Math.max(0, Math.ceil((RIGHELLO - inizio) / k / fine)), al = Math.min(massimo, (lungo - inizio) / k) / fine;
      for (let i = da; i <= al + 1e-6; i++) {
        const v = i * fine, p = Math.round(inizio + v * k) + 0.5;
        const grande = Math.abs(v / passo - Math.round(v / passo)) < 1e-6;
        const alto = grande ? 9 : 4;
        if (orizz) { g.moveTo(p, RIGHELLO); g.lineTo(p, RIGHELLO - alto); } else { g.moveTo(RIGHELLO, p); g.lineTo(RIGHELLO - alto, p); }
        if (!grande) continue;
        const t = String(Math.round(v * 100) / 100);
        if (orizz) g.fillText(t, p + 2, 9);
        else {
          g.save();
          g.translate(9, p - 2);
          g.rotate(-Math.PI / 2);
          g.fillText(t, 0, 0);
          g.restore();
        }
      }
    };
    tacche(vx, l, true);
    tacche(vy, a, false);
    g.stroke();
    // il punto sotto il mouse
    const m = this.#ultimo;
    if (this.#mouse) {
      g.strokeStyle = ROSSO;
      g.beginPath();
      g.moveTo(m.x, 0); g.lineTo(m.x, RIGHELLO); g.moveTo(0, m.y); g.lineTo(RIGHELLO, m.y);
      g.stroke();
    }
    g.fillStyle = stile.getPropertyValue("--contenitore");
    g.fillRect(0, 0, RIGHELLO, RIGHELLO);
    g.fillStyle = stile.getPropertyValue("--testo-2");
    g.fillText("mm", 2, 13);
  }

  // ---- punti --------------------------------------------------------------------------------------
  #mm(px: number, py: number): Vec2 {
    return [(px - this.#vista.x) / this.#vista.k, (py - this.#vista.y) / this.#vista.k];
  }
  #posto(e: PointerEvent | WheelEvent | MouseEvent): Vec2 {
    const r = this.#sopra.getBoundingClientRect();
    return [e.clientX - r.left, e.clientY - r.top];
  }
  #finestra(id: string | null): Finestra | null {
    return this.o.foglio()?.finestre.find((z) => z.id === id) ?? null;
  }
  #agganci(): Agganci {
    return { griglia: this.griglia ? this.passo : null, oggetti: this.oggetti };
  }
  /** Oggetto solo, con le maniglie per cambiarne la misura. */
  #conManiglie(f: Foglio): { id: string; r: Rettangolo; proporzioni: boolean } | null {
    if (this.scelti.size !== 1 || this.dentro || !this.o.modificabile() || this.strumento !== "scegli") return null;
    const [id] = this.scelti;
    const z = f.finestre.find((q) => q.id === id);
    if (z) return { id, r: z, proporzioni: false };
    const a = f.annotazioni.find((q) => q.id === id);
    if (a && (a.tipo === "rettangolo" || a.tipo === "nuvola" || a.tipo === "immagine")) return { id, r: a, proporzioni: a.tipo === "immagine" };
    return null;
  }
  #maniglia([x, y]: Vec2, tocco: boolean): { maniglia: Maniglia; id: string; r: Rettangolo; proporzioni: boolean } | null {
    const f = this.o.foglio();
    const c = f && this.#conManiglie(f);
    if (!c) return null;
    const s = tocco ? 18 : 8;
    const { k, x: vx, y: vy } = this.#vista;
    for (const [m, [px, py]] of maniglie(c.r)) if (Math.abs(vx + px * k - x) <= s && Math.abs(vy + py * k - y) <= s) return { maniglia: m, ...c };
    return null;
  }
  /** Punto dello strumento: in metri del disegno (agganciato agli estremi delle linee) o in mm sul foglio. */
  #puntoStrumento(px: Vec2, raddrizza: boolean): Vec2 | null {
    const f = this.o.foglio()!;
    const mm = this.#mm(...px);
    const s = this.strumento;
    if (NELLA_FINESTRA.has(s) && !this.#finestraStrumento) {
      const id = f.finestre.toReversed().find((z) => mm[0] >= z.x && mm[0] <= z.x + z.larga && mm[1] >= z.y && mm[1] <= z.y + z.alta
        && this.o.disegno(z) && (s !== "sezione" || z.soggetto.tipo === "pianta"))?.id;
      if (!id) return null;
      this.#prossimaFinestra = id;
    }
    const primo = this.#punti.at(-1);
    if (s === "quota" || s === "sezione") {
      const z = this.#finestra(this.#finestraStrumento ?? this.#prossimaFinestra);
      const d = z && this.o.disegno(z);
      if (!z || !d) return null;
      const t = trasformaFinestra(z, d);
      const p = t.metri(mm);
      if (s === "quota" && this.#punti.length === 2) return p;
      const preso = vicino(d, p, 12 / this.#vista.k / t.k);
      if (preso) return preso;
      return primo && s === "sezione" ? diritto(primo, p, raddrizza) : p;
    }
    if (s === "dettaglio") return mm;
    const q = primo && (s === "linea" || s === "freccia") ? diritto(primo, mm, raddrizza) : mm;
    if (s === "segnalazione") return q;
    const a = aggancia({ x: q[0], y: q[1], larga: 0, alta: 0 }, lineeAggancio(f, new Set()), this.#agganci(), 6 / this.#vista.k, { x: [0], y: [0] });
    this.#guide = a.guide;
    return [centesimo(q[0] + a.dx), centesimo(q[1] + a.dy)];
  }
  #prossimaFinestra: string | null = null;

  #zoom(cx: number, cy: number, f: number): void {
    const v = this.#vista;
    if (!v.k) return;
    const k = Math.min(80, Math.max(0.05, v.k * f));
    v.x = cx - ((cx - v.x) * k) / v.k;
    v.y = cy - ((cy - v.y) * k) / v.k;
    v.k = k;
    this.suVista?.();
    this.#presto();
  }
  /** la vista è cambiata (percentuale nella barra) */
  suVista: (() => void) | null = null;

  // ---- eventi ---------------------------------------------------------------------------------------
  #eventi(): void {
    const t = this.#sopra;
    t.addEventListener("wheel", (e) => {
      e.preventDefault();
      const [x, y] = this.#posto(e);
      const z = this.#finestra(this.dentro);
      if (z && (e.ctrlKey || e.altKey) && !z.bloccata && this.o.modificabile()) {
        // dentro una finestra Ctrl + rotella cambia la scala, tenendo fermo il punto sotto il mouse
        const i = SCALE_FINESTRA.findIndex((s) => s >= z.scala);
        const j = Math.min(SCALE_FINESTRA.length - 1, Math.max(0, (i < 0 ? SCALE_FINESTRA.length : i) + (e.deltaY > 0 ? 1 : -1)));
        this.#scala(z, SCALE_FINESTRA[j], this.#mm(x, y));
        return;
      }
      if (e.shiftKey && !e.ctrlKey) {
        this.#vista.x -= e.deltaY || e.deltaX;
        return this.#presto();
      }
      this.#zoom(x, y, Math.exp(-e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.0015)));
    }, { passive: false });
    t.addEventListener("pointerdown", (e) => this.#giu(e));
    t.addEventListener("pointermove", (e) => this.#muove(e));
    t.addEventListener("pointerup", (e) => this.#su(e));
    t.addEventListener("pointercancel", (e) => this.#su(e));
    t.addEventListener("pointerleave", () => {
      if (this.#gesto) return;
      this.#mouse = null;
      this.#presto();
    });
    t.addEventListener("contextmenu", (e) => e.preventDefault());
    t.addEventListener("dblclick", (e) => {
      const f = this.o.foglio();
      if (!f || this.strumento !== "scegli") return;
      const mm = this.#mm(...this.#posto(e));
      const id = f.finestre.toReversed().find((z) => mm[0] >= z.x && mm[0] <= z.x + z.larga && mm[1] >= z.y && mm[1] <= z.y + z.alta)?.id;
      const sopra = trova(f, mm, 4 / this.#vista.k);
      if (id && (sopra === id || !sopra)) this.entra(this.dentro === id ? null : id);
    });
    t.addEventListener("keydown", (e) => this.#tasto(e));
    t.addEventListener("keyup", (e) => { if (e.key === " ") this.#spazio = false; });
    t.addEventListener("blur", () => { this.#spazio = false; });
  }
  #scala(z: Finestra, scala: number, fermo: Vec2): void {
    const f = this.o.foglio()!;
    const d = this.o.disegno(z);
    const prima = trasformaFinestra(z, d).metri(fermo);
    const c = z.centro ?? (d ? [(d.riquadro[0] + d.riquadro[2]) / 2, (d.riquadro[1] + d.riquadro[3]) / 2] : [0, 0]) as Vec2;
    const dopo = trasformaFinestra({ ...z, scala, centro: c }, d).metri(fermo);
    this.o.cambia(conFinestra(f, z.id, { scala, centro: [c[0] + prima[0] - dopo[0], c[1] + prima[1] - dopo[1]] }), `scala ${z.id}`);
  }
  #giu(e: PointerEvent): void {
    const f = this.o.foglio();
    if (!f) return;
    const px = this.#posto(e);
    this.#sopra.focus({ preventScroll: true });
    this.#sopra.setPointerCapture(e.pointerId);
    this.#dita.set(e.pointerId, { x: px[0], y: px[1] });
    if (this.#dita.size > 1) {
      // due dita: si ingrandisce e si sposta; il gesto di prima si chiude dov'è
      this.#gesto = null;
      this.#guide = [];
      this.#pinzato = true;
      this.#distanza = 0;
      return;
    }
    this.#pinzato = false;
    this.#giuDove = px;
    this.#ultimo = { x: px[0], y: px[1] };
    const mm = this.#mm(...px);
    const mod = this.o.modificabile();
    if (e.button === 1 || e.button === 2 || this.#spazio || this.anteprima) return void (this.#gesto = { tipo: "scorri" });
    if (this.strumento !== "scegli") {
      this.#puntoGiu = this.#puntoStrumento(px, e.shiftKey);
      this.#mouse = this.#puntoGiu;
      if (this.#puntoGiu && NELLA_FINESTRA.has(this.strumento)) this.#finestraStrumento ??= this.#prossimaFinestra;
      return void (this.#gesto = { tipo: "strumento" });
    }
    const tocco = e.pointerType !== "mouse";
    if (this.dentro) {
      const z = this.#finestra(this.dentro);
      if (z && mm[0] >= z.x && mm[0] <= z.x + z.larga && mm[1] >= z.y && mm[1] <= z.y + z.alta) {
        this.#gesto = mod && !z.bloccata ? { tipo: "contenuto", da: mm, partenza: f } : { tipo: "scorri" };
        return;
      }
      this.entra(null);
    }
    const g = this.#maniglia(px, tocco);
    if (g) return void (this.#gesto = { tipo: "tira", da: mm, maniglia: g.maniglia, id: g.id, partenza: f, prima: { ...g.r } });
    const id = trova(f, mm, (tocco ? 8 : 4) / this.#vista.k);
    if (e.shiftKey && !id) return void (this.#gesto = { tipo: "area", da: mm, a: mm });
    // col dito si sposta solo ciò che è già scelto: altrimenti scorrere il foglio muoverebbe le finestre
    if (id && mod && (!tocco || this.scelti.has(id))) {
      if (!this.scelti.has(id)) {
        this.scelti = e.shiftKey || e.ctrlKey || e.metaKey ? new Set([...this.scelti, id]) : new Set([id]);
        this.o.sceltaCambiata();
      } else if (e.shiftKey || e.ctrlKey || e.metaKey) {
        this.scelti.delete(id);
        this.o.sceltaCambiata();
        this.#presto();
        return;
      }
      this.#gesto = { tipo: "sposta", da: mm, partenza: f, mosso: false };
      this.#presto();
      return;
    }
    this.#gesto = { tipo: "scorri" };
  }
  #muove(e: PointerEvent): void {
    const f = this.o.foglio();
    if (!f) return;
    const px = this.#posto(e);
    const dito = this.#dita.get(e.pointerId);
    const mm = this.#mm(...px);
    if (dito && this.#dita.size === 2) {
      const [a0, b0] = [...this.#dita.values()].map((d) => ({ ...d }));
      dito.x = px[0];
      dito.y = px[1];
      const [a, b] = [...this.#dita.values()];
      const n = Math.hypot(a.x - b.x, a.y - b.y);
      this.#vista.x += (a.x + b.x - a0.x - b0.x) / 2;
      this.#vista.y += (a.y + b.y - a0.y - b0.y) / 2;
      if (this.#distanza) this.#zoom((a.x + b.x) / 2, (a.y + b.y) / 2, n / this.#distanza);
      this.#distanza = n;
      return this.#presto();
    }
    const g = this.#gesto;
    if (dito && g) {
      const [ax, ay] = [px[0] - dito.x, px[1] - dito.y];
      if (g.tipo === "scorri") {
        this.#vista.x += ax;
        this.#vista.y += ay;
      } else if (g.tipo === "sposta") this.#sposta(g, mm, e.altKey);
      else if (g.tipo === "tira") this.#tira(g, mm, e.altKey, e.shiftKey);
      else if (g.tipo === "area") g.a = mm;
      else if (g.tipo === "contenuto") {
        const z = g.partenza.finestre.find((q) => q.id === this.dentro);
        if (z) {
          const d = this.o.disegno(z);
          const t = trasformaFinestra(z, d);
          const [p, q] = [t.metri(g.da), t.metri(mm)];
          const c = z.centro ?? (d ? [(d.riquadro[0] + d.riquadro[2]) / 2, (d.riquadro[1] + d.riquadro[3]) / 2] : [0, 0]);
          this.o.cambia(conFinestra(f, z.id, { centro: [c[0] + p[0] - q[0], c[1] + p[1] - q[1]] }), "contenuto");
        }
      }
      dito.x = px[0];
      dito.y = px[1];
    }
    this.#ultimo = { x: px[0], y: px[1] };
    if (this.strumento !== "scegli") {
      this.#guide = [];
      this.#mouse = this.#puntoStrumento(px, e.shiftKey);
    } else {
      this.#mouse = mm;
      if (!g) {
        const m = this.o.modificabile() ? this.#maniglia(px, false) : null;
        this.#sopra.style.cursor = m ? CURSORI[m.maniglia] : this.dentro ? "grab" : trova(f, mm, 4 / this.#vista.k) && this.o.modificabile() ? "move" : "";
      }
    }
    this.#presto();
  }
  #sposta(g: Extract<Gesto, { tipo: "sposta" }>, mm: Vec2, libero: boolean): void {
    let [dx, dy] = [mm[0] - g.da[0], mm[1] - g.da[1]];
    if (!g.mosso && Math.hypot(dx, dy) * this.#vista.k < 4) return;
    g.mosso = true;
    // le segnalazioni restano dove sono state appuntate
    const ids = new Set([...this.scelti].filter((id) => !g.partenza.annotazioni.some((a) => a.id === id && a.tipo === "segnalazione")));
    if (!ids.size) return;
    const r = insieme(g.partenza, ids);
    this.#guide = [];
    if (r && !libero) {
      const a = aggancia({ ...r, x: r.x + dx, y: r.y + dy }, lineeAggancio(g.partenza, ids), this.#agganci(), 6 / this.#vista.k);
      dx += a.dx;
      dy += a.dy;
      this.#guide = a.guide;
    }
    this.o.cambia(sposta(g.partenza, ids, centesimo(dx), centesimo(dy)), "sposta");
  }
  #tira(g: Extract<Gesto, { tipo: "tira" }>, mm: Vec2, libero: boolean, proporzioni: boolean): void {
    const m = g.maniglia;
    const z = g.partenza.finestre.find((q) => q.id === g.id);
    const immagine = g.partenza.annotazioni.some((a) => a.id === g.id && a.tipo === "immagine");
    const tiene = immagine !== proporzioni;
    let r = tira(g.prima, m, mm[0] - g.da[0], mm[1] - g.da[1], 10, tiene);
    this.#guide = [];
    if (!libero && !tiene) {
      const punti = { x: m.includes("e") ? [1] : ["o", "no", "so"].includes(m) ? [0] : [], y: m.startsWith("s") ? [1] : m.startsWith("n") ? [0] : [] };
      const a = aggancia(r, lineeAggancio(g.partenza, new Set([g.id])), this.#agganci(), 6 / this.#vista.k, punti);
      r = tira(g.prima, m, mm[0] - g.da[0] + a.dx, mm[1] - g.da[1] + a.dy, 10);
      this.#guide = a.guide;
    }
    r = { x: centesimo(r.x), y: centesimo(r.y), larga: centesimo(r.larga), alta: centesimo(r.alta) };
    if (!z) return this.o.cambia(conAnnotazione(g.partenza, g.id, r), "tira");
    // il disegno sta fermo: si apre o si chiude il riquadro, come una tenda
    const d = this.o.disegno(z);
    const centro = z.centro || d ? trasformaFinestra(z, d).metri([r.x + r.larga / 2, r.y + r.alta / 2]) : null;
    this.o.cambia(conFinestra(g.partenza, g.id, { ...r, centro }), "tira");
  }
  #su(e: PointerEvent): void {
    const era = this.#dita.delete(e.pointerId);
    if (this.#pinzato) {
      if (!this.#dita.size) this.#pinzato = false;
      this.ridisegna();
      return;
    }
    const g = this.#gesto;
    this.#gesto = null;
    this.#guide = [];
    const f = this.o.foglio();
    if (!era || !f) return;
    const px = this.#posto(e);
    const mm = this.#mm(...px);
    if (e.type === "pointercancel") {
      this.o.fineCambio();
      return this.ridisegna();
    }
    if (g?.tipo === "strumento") this.#puntoPreso(px, e.shiftKey);
    else if (g?.tipo === "area") {
      const q = daPunti(g.da, mm);
      this.scelti = new Set([
        ...f.finestre.filter((z) => contiene(q, z)).map((z) => z.id), ...f.annotazioni.filter((a) => contiene(q, ingombro(a, f.finestre))).map((a) => a.id),
      ]);
      this.o.sceltaCambiata();
    } else if (g?.tipo === "scorri" && e.button === 0) {
      const fermo = Math.hypot(px[0] - this.#giuDove[0], px[1] - this.#giuDove[1]) < 5;
      if (fermo) this.#clic(f, mm, e);
    } else if (g?.tipo === "sposta" && !g.mosso) this.#pin(f, mm);
    this.o.fineCambio();
    this.ridisegna();
  }
  #giuDove: Vec2 = [0, 0];
  /** Segnalazione sotto il punto: si apre. */
  #pin(f: Foglio, mm: Vec2): boolean {
    const s = 11 / this.#vista.k;
    const a = f.annotazioni.toReversed().find((q) => q.tipo === "segnalazione" && Math.hypot(q.x - mm[0], q.y - mm[1]) <= Math.max(4, s));
    const id = a?.tipo === "segnalazione" ? a.segnalazione : this.o.segnalazioni().find((q) => Math.hypot(q.x - mm[0], q.y - mm[1]) <= s)?.id;
    if (id) this.o.apriSegnalazione(id);
    return !!id;
  }
  #clic(f: Foglio, mm: Vec2, e: PointerEvent): void {
    if (this.anteprima || this.#pin(f, mm)) return;
    const id = trova(f, mm, (e.pointerType === "mouse" ? 4 : 8) / this.#vista.k);
    const nuovi = new Set(id ? [id] : []);
    if (this.scelti.size === nuovi.size && [...nuovi].every((x) => this.scelti.has(x))) return;
    this.scelti = nuovi;
    this.o.sceltaCambiata();
  }
  #puntoPreso(px: Vec2, raddrizza: boolean): void {
    const s = this.strumento;
    const p = this.#puntoStrumento(px, raddrizza);
    this.#guide = [];
    if (!p) return this.o.fatto(s, [], null);
    // rettangoli e linee: si traccia trascinando oppure con due tocchi
    const inizio = this.#puntoGiu;
    this.#puntoGiu = null;
    const trascinato = Math.hypot(px[0] - this.#giuDove[0], px[1] - this.#giuDove[1]) > 8;
    if (trascinato && PUNTI[s] >= 2 && !this.#punti.length && inizio) this.#punti.push(inizio);
    const ultimo = this.#punti.at(-1);
    if (ultimo && Math.hypot(ultimo[0] - p[0], ultimo[1] - p[1]) < 1e-3) return;
    if (NELLA_FINESTRA.has(s) && !this.#finestraStrumento) this.#finestraStrumento = this.#prossimaFinestra;
    this.#punti.push(p);
    this.#mouse = p;
    if (this.#punti.length < PUNTI[s]) return this.#presto();
    const punti = this.#punti;
    const z = this.#finestra(this.#finestraStrumento);
    this.#punti = [];
    this.#finestraStrumento = null;
    this.o.fatto(s, punti, z);
  }
  #puntoGiu: Vec2 | null = null;

  #tasto(e: KeyboardEvent): void {
    const f = this.o.foglio();
    if (!f || e.key === "Tab") return;
    const mod = this.o.modificabile();
    const ctrl = e.ctrlKey || e.metaKey;
    const fatto = () => {
      e.preventDefault();
      e.stopPropagation();
    };
    if (ctrl) {
      const c = ({ z: e.shiftKey ? "ripeti" : "annulla", y: "ripeti", c: "copia", x: "taglia", v: "incolla", d: "duplica", a: "tutto", s: "salva" } as const)[e.key.toLowerCase()];
      if (c && (mod || c === "copia" || c === "tutto")) {
        fatto();
        this.o.comando(c);
      }
      return;
    }
    if (!/^F\d/.test(e.key)) e.stopPropagation(); // le lettere sono scorciatoie del 3D
    switch (e.key) {
      case "Escape":
        fatto();
        if (this.#punti.length || this.strumento !== "scegli") {
          this.usa("scegli");
          this.o.sceltaCambiata();
        } else if (this.dentro) this.entra(null);
        else if (this.scelti.size) {
          this.scelti = new Set();
          this.o.sceltaCambiata();
        }
        return this.#presto();
      case "Enter": {
        fatto();
        const [id] = this.scelti;
        if (this.scelti.size === 1 && this.#finestra(id)) this.entra(this.dentro === id ? null : id);
        return;
      }
      case " ": this.#spazio = true; return fatto();
      case "+": case "=": fatto(); return this.zoom(1.25);
      case "-": fatto(); return this.zoom(0.8);
      case "0": fatto(); return this.adatta();
      case "Delete": case "Backspace":
        if (mod && this.scelti.size && !this.dentro) { fatto(); this.o.comando("togli"); }
        return;
    }
    const verso: Record<string, Vec2> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
    const d = verso[e.key];
    if (!d) return;
    fatto();
    const z = this.#finestra(this.dentro);
    if (z && mod && !z.bloccata) {
      const t = trasformaFinestra(z, this.o.disegno(z));
      const passo = e.shiftKey ? 10 : 1, c: Vec2 = [z.x + z.larga / 2, z.y + z.alta / 2];
      return this.o.cambia(conFinestra(f, z.id, { centro: t.metri([c[0] - d[0] * passo, c[1] - d[1] * passo]) }), "tasti");
    }
    if (this.scelti.size && mod) return this.o.cambia(sposta(f, this.scelti, d[0] * (e.shiftKey ? 10 : 1), d[1] * (e.shiftKey ? 10 : 1)), "tasti");
    this.#vista.x -= d[0] * 40;
    this.#vista.y -= d[1] * 40;
    this.#presto();
  }
}

const centesimo = (v: number): number => Math.round(v * 100) / 100;
export const daPunti = (a: Vec2, b: Vec2): Rettangolo =>
  ({ x: Math.min(a[0], b[0]), y: Math.min(a[1], b[1]), larga: Math.abs(a[0] - b[0]), alta: Math.abs(a[1] - b[1]) });
const contiene = (q: Rettangolo, r: Rettangolo): boolean =>
  r.x >= q.x && r.y >= q.y && r.x + r.larga <= q.x + q.larga && r.y + r.alta <= q.y + q.alta;
export const distanzaQuota = (a: Vec2, b: Vec2, m: Vec2): number => {
  const l = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
  return ((m[0] - a[0]) * -(b[1] - a[1]) + (m[1] - a[1]) * (b[0] - a[0])) / l;
};
/** Entro due gradi (o sempre, con Maiusc) la linea si mette in orizzontale o in verticale. */
function diritto(a: Vec2, p: Vec2, sempre: boolean): Vec2 {
  const dx = Math.abs(p[0] - a[0]), dy = Math.abs(p[1] - a[1]);
  const soglia = sempre ? 1 : 0.035;
  if (dy <= dx * soglia) return [p[0], a[1]];
  return dx <= dy * soglia ? [a[0], p[1]] : p;
}
/** Estremo di linea più vicino, entro [soglia] metri. */
function vicino(d: DisegnoFinestra, p: Vec2, soglia: number): Vec2 | null {
  let meglio = soglia;
  let preso: Vec2 | null = null;
  for (const s of [d.sezione, d.proiezione, ...(d.colorati?.values() ?? [])]) {
    for (let i = 0; i + 1 < s.length; i += 2) {
      const ax = Math.abs(s[i] - p[0]);
      if (ax > meglio) continue;
      const q = Math.hypot(ax, s[i + 1] - p[1]);
      if (q < meglio) {
        meglio = q;
        preso = [s[i], s[i + 1]];
      }
    }
  }
  return preso;
}
function insieme(f: Foglio, ids: ReadonlySet<string>): Rettangolo | null {
  const r = [...f.finestre.filter((z) => ids.has(z.id)), ...f.annotazioni.filter((a) => ids.has(a.id)).map((a) => ingombro(a, f.finestre))];
  if (!r.length) return null;
  const x = Math.min(...r.map((q) => q.x)), y = Math.min(...r.map((q) => q.y));
  return { x, y, larga: Math.max(...r.map((q) => q.x + q.larga)) - x, alta: Math.max(...r.map((q) => q.y + q.alta)) - y };
}
function maniglie(r: Rettangolo): [Maniglia, Vec2][] {
  const { x, y, larga: l, alta: a } = r;
  return [["no", [x, y]], ["n", [x + l / 2, y]], ["ne", [x + l, y]], ["e", [x + l, y + a / 2]], ["se", [x + l, y + a]], ["s", [x + l / 2, y + a]],
    ["so", [x, y + a]], ["o", [x, y + a / 2]]];
}
function righe(g: CanvasRenderingContext2D, t: string, larga: number): string[] {
  const r: string[] = [];
  let riga = "";
  for (const p of t.split(" ")) {
    const x = riga ? `${riga} ${p}` : p;
    if (riga && g.measureText(x).width > larga) {
      r.push(riga);
      riga = p;
    } else riga = x;
  }
  return riga ? [...r, riga] : r;
}
