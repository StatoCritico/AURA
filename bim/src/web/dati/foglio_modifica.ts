/** Modifiche del foglio: funzioni pure (il foglio di partenza non si tocca mai) e storia per annullare e ripetere. */
import { type Annotazione, type Carta, type Finestra, type Foglio, FORMATO_FOGLIO, PENNE, type Soggetto, type Vec2 } from "./foglio";
import { ingombro, type Rettangolo } from "./foglio_geometria";

const ISO: Record<string, [number, number]> = { A4: [210, 297], A3: [297, 420], A2: [420, 594], A1: [594, 841], A0: [841, 1189] };
export const NOMI_CARTA = ["A4", "A3", "A2", "A1", "A0", "lungo", "libero"] as const;
export const SCALE_FINESTRA = [1, 2, 5, 10, 20, 25, 50, 75, 100, 200, 250, 500, 1000, 2000, 5000];
export const MARGINI = { sinistra: 20, destra: 10, alto: 10, basso: 10 };
const LATO = { min: 100, max: 5000 };
const limita = (v: number, min: number, max: number) => Math.min(max, Math.max(min, v));

/** Senza crypto.randomUUID: in HTTP, sulla rete interna, il browser non la dà. */
export const nuovoId = (): string => Array.from(crypto.getRandomValues(new Uint8Array(8)), (x) => x.toString(16).padStart(2, "0")).join("");
export const orizzontale = (c: Carta): boolean => c.larga >= c.alta;

/** Carta del formato chiesto; margini e verso restano quelli di prima. */
export function carta(nome: string, orizzontali = true, prima?: Carta, misure?: { larga: number; alta: number }): Carta {
  const margini = { ...(prima?.margini ?? MARGINI) };
  const iso = ISO[nome];
  if (iso) {
    const [corto, lungo] = iso;
    return { nome, larga: orizzontali ? lungo : corto, alta: orizzontali ? corto : lungo, margini };
  }
  // «lungo»: altezza di un A3 in piedi, larghezza a piacere
  const m = misure ?? (nome === "lungo" ? { larga: Math.max(840, prima?.larga ?? 0), alta: 297 } : { larga: prima?.larga ?? 420, alta: prima?.alta ?? 297 });
  return { nome, larga: limita(m.larga, LATO.min, LATO.max), alta: limita(m.alta, LATO.min, LATO.max), margini };
}
export function foglioNuovo(c: Carta = carta("A3")): Foglio {
  return { formato: FORMATO_FOGLIO, carta: c, cartiglio: null, campi: {}, finestre: [], annotazioni: [], penne: structuredClone(PENNE) };
}
/** Un foglio letto dall'archivio: ciò che manca prende il valore normale. Null se il formato non si conosce. */
export function leggiFoglio(x: unknown): Foglio | null {
  const f = x as Partial<Foglio> | null;
  if (!f || typeof f !== "object") return null;
  if (f.formato !== undefined && f.formato !== FORMATO_FOGLIO) return null;
  const base = foglioNuovo();
  return {
    ...base, ...f, formato: FORMATO_FOGLIO,
    carta: { ...base.carta, ...f.carta, margini: { ...MARGINI, ...f.carta?.margini } },
    campi: { ...f.campi }, penne: { ...base.penne, ...f.penne },
    finestre: (f.finestre ?? []).map((z) => ({ ...finestraNuova({ tipo: "vuota" }, [], z), ...z })),
    annotazioni: [...(f.annotazioni ?? [])],
  };
}
export function finestraNuova(soggetto: Soggetto, versioni: string[], r: Rettangolo, altro: Partial<Finestra> = {}): Finestra {
  return {
    id: nuovoId(), soggetto, versioni: [...versioni], x: r.x, y: r.y, larga: r.larga, alta: r.alta, scala: 100, ruota: 0, centro: null,
    titolo: "", mostra_titolo: true, cornice: true, bloccata: false, nascoste: false, classi_spente: [], lente: null, quote: [], ...altro,
  };
}
export function areaUtile(c: Carta): Rettangolo {
  const m = c.margini;
  return { x: m.sinistra, y: m.alto, larga: Math.max(1, c.larga - m.sinistra - m.destra), alta: Math.max(1, c.alta - m.alto - m.basso) };
}
/** La scala più grande dell'elenco che fa stare un disegno (metri) in un riquadro (mm). */
export function scalaAdatta(r: [number, number, number, number], larga: number, alta: number): number {
  const serve = Math.max(((r[2] - r[0]) * 1000) / larga, ((r[3] - r[1]) * 1000) / alta) * 1.02;
  return SCALE_FINESTRA.find((s) => s >= serve) ?? Math.max(1, Math.ceil(serve / 1000) * 1000);
}
/** Posto libero per una finestra, col titolo sotto: il primo, riga per riga, che non copre altre finestre né il cartiglio. */
export function postoLibero(f: Foglio, larga: number, alta: number, cartiglio = { larga: 0, alta: 0 }): Rettangolo | null {
  const u = areaUtile(f.carta);
  const a = { x: u.x + 5, y: u.y + 5, larga: u.larga - 10, alta: u.alta - 10 };
  const angolo = { x: u.x + u.larga - cartiglio.larga, y: u.y + u.alta - cartiglio.alta, ...cartiglio };
  for (let y = a.y; y + alta <= a.y + a.alta + 0.1; y += 5) {
    for (let x = a.x; x + larga <= a.x + a.larga + 0.1; x += 5) {
      const r = { x, y, larga, alta };
      if (!siToccano(r, angolo) && !f.finestre.some((z) => siToccano(r, { x: z.x - 4, y: z.y - 2, larga: z.larga + 8, alta: z.alta + (z.mostra_titolo ? 10 : 4) }))) return r;
    }
  }
  return null;
}
/** Se il posto non c'è si sovrappone, un po' spostata dalle altre: la si muove a mano. */
export function postoComunque(f: Foglio, larga: number, alta: number, cartiglio?: { larga: number; alta: number }): Rettangolo {
  const a = areaUtile(f.carta);
  const n = 5 + 10 * (f.finestre.length % 5);
  return postoLibero(f, larga, alta, cartiglio) ?? { x: a.x + n, y: a.y + n, larga: Math.min(larga, a.larga - n), alta: Math.min(alta, a.alta - n) };
}
/** Le scale da provare in ordine: quella chiesta e le quattro più piccole dopo. */
export const scaleDa = (scala: number): number[] => [scala, ...SCALE_FINESTRA.filter((s) => s > scala).slice(0, 4)];
export const siToccano = (a: Rettangolo, b: Rettangolo): boolean =>
  a.x < b.x + b.larga && b.x < a.x + a.larga && a.y < b.y + b.alta && b.y < a.y + a.alta;

// ---- oggetti --------------------------------------------------------------------------------------
export const conFinestra = (f: Foglio, id: string, c: Partial<Finestra>): Foglio =>
  ({ ...f, finestre: f.finestre.map((z) => (z.id === id ? { ...z, ...c } : z)) });
export const conAnnotazione = (f: Foglio, id: string, c: Partial<Annotazione>): Foglio =>
  ({ ...f, annotazioni: f.annotazioni.map((a) => (a.id === id ? ({ ...a, ...c } as Annotazione) : a)) });
export const aggiungiFinestra = (f: Foglio, ...z: Finestra[]): Foglio => ({ ...f, finestre: [...f.finestre, ...z] });
export const aggiungiAnnotazione = (f: Foglio, ...a: Annotazione[]): Foglio => ({ ...f, annotazioni: [...f.annotazioni, ...a] });

/** Toglie gli oggetti; le scale grafiche di una finestra tolta se ne vanno con lei. */
export function togli(f: Foglio, ids: ReadonlySet<string>): Foglio {
  return {
    ...f, finestre: f.finestre.filter((z) => !ids.has(z.id)),
    annotazioni: f.annotazioni.filter((a) => !ids.has(a.id) && !(a.tipo === "scala_grafica" && ids.has(a.finestra))),
  };
}
const spostata = (a: Annotazione, dx: number, dy: number): Annotazione =>
  "punti" in a ? { ...a, punti: a.punti.map(([x, y]): Vec2 => [x + dx, y + dy]) } : { ...a, x: a.x + dx, y: a.y + dy };
export function sposta(f: Foglio, ids: ReadonlySet<string>, dx: number, dy: number): Foglio {
  return {
    ...f, finestre: f.finestre.map((z) => (ids.has(z.id) ? { ...z, x: z.x + dx, y: z.y + dy } : z)),
    annotazioni: f.annotazioni.map((a) => (ids.has(a.id) ? spostata(a, dx, dy) : a)),
  };
}
export type Maniglia = "no" | "n" | "ne" | "e" | "se" | "s" | "so" | "o";
/** Riquadro dopo aver tirato una maniglia; [minimo] mm per lato. */
export function tira(r: Rettangolo, m: Maniglia, dx: number, dy: number, minimo = 10, proporzioni = false): Rettangolo {
  let { x, y, larga, alta } = r;
  if (m.includes("e")) larga = Math.max(minimo, larga + dx);
  if (m === "o" || m === "no" || m === "so") {
    const l = Math.max(minimo, larga - dx);
    x += larga - l;
    larga = l;
  }
  if (m.startsWith("s")) alta = Math.max(minimo, alta + dy);
  if (m.startsWith("n")) {
    const a = Math.max(minimo, alta - dy);
    y += alta - a;
    alta = a;
  }
  if (proporzioni && m.length === 2 && r.larga && r.alta) {
    const k = Math.max(larga / r.larga, alta / r.alta);
    const l = r.larga * k, a = r.alta * k;
    if (m === "o" || m === "no" || m === "so") x += larga - l;
    if (m.startsWith("n")) y += alta - a;
    larga = l;
    alta = a;
  }
  return { x, y, larga, alta };
}
export type Ordine = "primo" | "avanti" | "indietro" | "ultimo";
/** Chi sta sopra: l'ultimo dell'elenco si disegna per ultimo. Finestre e annotazioni hanno due elenchi distinti. */
export function ordina(f: Foglio, id: string, o: Ordine): Foglio {
  const muovi = <T extends { id: string }>(l: T[]): T[] => {
    const i = l.findIndex((x) => x.id === id);
    if (i < 0) return l;
    const r = l.slice();
    const [x] = r.splice(i, 1);
    r.splice(limita(o === "primo" ? r.length : o === "ultimo" ? 0 : o === "avanti" ? i + 1 : i - 1, 0, r.length), 0, x);
    return r;
  };
  return { ...f, finestre: muovi(f.finestre), annotazioni: muovi(f.annotazioni) };
}

/** Oggetti copiati: valgono anche su un'altra tavola. */
export interface Appunti { tipo: "aura-carta"; finestre: Finestra[]; annotazioni: Annotazione[] }
export function copia(f: Foglio, ids: ReadonlySet<string>): Appunti {
  return structuredClone({
    tipo: "aura-carta" as const, finestre: f.finestre.filter((z) => ids.has(z.id)),
    // una segnalazione è una sola: sta sulla tavola dov'è nata
    annotazioni: f.annotazioni.filter((a) => ids.has(a.id) && a.tipo !== "segnalazione"),
  });
}
export function incolla(f: Foglio, a: Appunti, dx = 10, dy = 10): { foglio: Foglio; ids: Set<string> } {
  const nuovi = new Map<string, string>();
  const finestre = structuredClone(a.finestre).map((z) => {
    const id = nuovoId();
    nuovi.set(z.id, id);
    return { ...z, id, quote: z.quote.map((q) => ({ ...q, id: nuovoId() })) };
  });
  const annotazioni = structuredClone(a.annotazioni)
    .filter((x) => x.tipo !== "scala_grafica" || nuovi.has(x.finestra) || f.finestre.some((z) => z.id === x.finestra))
    .map((x) => {
      const id = nuovoId();
      return { ...x, id, ...(x.tipo === "scala_grafica" ? { finestra: nuovi.get(x.finestra) ?? x.finestra } : {}) } as Annotazione;
    });
  const ids = new Set([...finestre, ...annotazioni].map((x) => x.id));
  return { foglio: sposta(aggiungiAnnotazione(aggiungiFinestra(f, ...finestre), ...annotazioni), ids, dx, dy), ids };
}
export function leggiAppunti(testo: string): Appunti | null {
  try {
    const a = JSON.parse(testo) as Appunti;
    return a?.tipo === "aura-carta" && Array.isArray(a.finestre) && Array.isArray(a.annotazioni) ? a : null;
  } catch {
    return null;
  }
}

// ---- agganci --------------------------------------------------------------------------------------
export interface Guida { asse: "x" | "y"; valore: number }
export interface Agganci { griglia: number | null; oggetti: boolean }
/** Linee a cui ci si allinea: bordi e mezzerie delle altre finestre, dell'area utile e del foglio. */
export function lineeAggancio(f: Foglio, tranne: ReadonlySet<string>): { x: number[]; y: number[] } {
  const a = areaUtile(f.carta);
  const x = [a.x, a.x + a.larga / 2, a.x + a.larga], y = [a.y, a.y + a.alta / 2, a.y + a.alta];
  const metti = (r: Rettangolo) => {
    x.push(r.x, r.x + r.larga / 2, r.x + r.larga);
    y.push(r.y, r.y + r.alta / 2, r.y + r.alta);
  };
  for (const z of f.finestre) if (!tranne.has(z.id)) metti(z);
  for (const n of f.annotazioni) if (!tranne.has(n.id) && (n.tipo === "rettangolo" || n.tipo === "immagine")) metti(n);
  return { x, y };
}
/**
 * Correzione da aggiungere allo spostamento perché [r] combaci con una linea (entro [soglia] mm) o con la griglia.
 * [punti]: quali posizioni del riquadro contano (0 = inizio, 0,5 = mezzeria, 1 = fine). Gli oggetti vincono sulla griglia.
 */
export function aggancia(r: Rettangolo, linee: { x: number[]; y: number[] }, o: Agganci, soglia: number,
  punti: { x: number[]; y: number[] } = { x: [0, 0.5, 1], y: [0, 0.5, 1] }): { dx: number; dy: number; guide: Guida[] } {
  const guide: Guida[] = [];
  const asse = (k: "x" | "y"): number => {
    const da = k === "x" ? r.x : r.y, lungo = k === "x" ? r.larga : r.alta;
    if (!punti[k].length) return 0;
    let meglio: { d: number; valore: number } | null = null;
    if (o.oggetti) {
      for (const p of punti[k]) for (const v of linee[k]) {
        const d = v - (da + lungo * p);
        if (Math.abs(d) <= soglia && (!meglio || Math.abs(d) < Math.abs(meglio.d) - 1e-9)) meglio = { d, valore: v };
      }
    }
    if (meglio) {
      guide.push({ asse: k, valore: meglio.valore });
      return meglio.d;
    }
    if (!o.griglia) return 0;
    const q = da + lungo * punti[k][0];
    return Math.round(q / o.griglia) * o.griglia - q;
  };
  const dx = asse("x"), dy = asse("y");
  return { dx, dy, guide };
}

/** Oggetto sotto un punto (mm), dal più in alto. */
export function trova(f: Foglio, [x, y]: Vec2, tolleranza: number): string | null {
  const dentro = (r: Rettangolo) => x >= r.x - tolleranza && x <= r.x + r.larga + tolleranza && y >= r.y - tolleranza && y <= r.y + r.alta + tolleranza;
  for (const a of f.annotazioni.toReversed()) {
    if (a.tipo === "linea" || a.tipo === "freccia") {
      for (let i = 1; i < a.punti.length; i++) if (distanzaSegmento([x, y], a.punti[i - 1], a.punti[i]) <= Math.max(1, tolleranza)) return a.id;
      continue;
    }
    const r = ingombro(a, f.finestre);
    if (!dentro(r)) continue;
    // rettangoli e nuvole si prendono dal bordo: dentro c'è il disegno
    if (a.tipo === "rettangolo" || a.tipo === "nuvola") {
      const b = Math.max(1.5, tolleranza);
      if (x > r.x + b && x < r.x + r.larga - b && y > r.y + b && y < r.y + r.alta - b) continue;
    }
    return a.id;
  }
  for (const z of f.finestre.toReversed()) if (dentro(z)) return z.id;
  return null;
}
export function distanzaSegmento(p: Vec2, a: Vec2, b: Vec2): number {
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const t = limita(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1), 0, 1);
  return Math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy);
}

// ---- storia ---------------------------------------------------------------------------------------
/** Annulla e ripeti senza limite nella sessione. Ogni passo è un foglio intero, ma le parti non toccate sono condivise. */
export class Storia {
  #prima: Foglio[] = [];
  #dopo: Foglio[] = [];
  #ora: Foglio;
  #unione: string | null = null;
  constructor(f: Foglio) {
    this.#ora = f;
  }
  get foglio(): Foglio {
    return this.#ora;
  }
  get annullabile(): boolean {
    return this.#prima.length > 0;
  }
  get ripetibile(): boolean {
    return this.#dopo.length > 0;
  }
  /** Con la stessa [unione] i passi di fila diventano uno (un trascinamento, una parola scritta). */
  applica(f: Foglio, unione: string | null = null): boolean {
    if (f === this.#ora) return false;
    if (!unione || unione !== this.#unione) this.#prima.push(this.#ora);
    this.#unione = unione;
    this.#ora = f;
    this.#dopo = [];
    return true;
  }
  /** Chiude il passo in corso: il prossimo cambiamento si annulla a parte. */
  chiudi(): void {
    this.#unione = null;
  }
  annulla(): boolean {
    const f = this.#prima.pop();
    if (!f) return false;
    this.#dopo.push(this.#ora);
    this.#ora = f;
    this.#unione = null;
    return true;
  }
  ripeti(): boolean {
    const f = this.#dopo.pop();
    if (!f) return false;
    this.#prima.push(this.#ora);
    this.#ora = f;
    this.#unione = null;
    return true;
  }
}
