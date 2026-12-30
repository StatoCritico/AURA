import type { ElementoIndice, Filtro, Operatore, PianoIndice } from "../tipi";

/**
 * Le condizioni di Esplora valutate nel browser: stessa semantica di common/bim/esplora.py (che fa testo). I casi di
 * tests/dati/filtri_casi.json e quelli a sorte di common/tests/test_bim_lenti.py confrontano i due: chi cambia una
 * regola qui la cambia anche là.
 */
export class FiltroNonValido extends Error {}

const SEMPLICI = new Set(["classe", "nome", "tipo", "codice", "guid", "id", "piano", "materiale"]);
export const OPERATORI: readonly Operatore[] = ["=", "!=", "contiene", ">", ">=", "<", "<=", "esiste", "manca"];
/** Campi che conoscono solo le lenti: vengono dal modello aperto e dalle verifiche salvate, non dall'indice. */
export const CAMPI_LENTE: Record<string, string> = {
  disciplina: "Disciplina del modello", modello: "Modello",
  "verifica.ids": "Esito dell'ultima verifica IDS", "verifica.interferenze": "Interferenze dell'ultima ricerca",
};
export const senzaValore = (op: string): boolean => op === "esiste" || op === "manca";

export function controllaCampo(campo: string, lente = false): string {
  const c = togliSpazi(campo ?? "");
  if (SEMPLICI.has(c) || (lente && Object.hasOwn(CAMPI_LENTE, c))) return c;
  if (c.startsWith("quantita.") && c.length > 9) return c;
  if (c.startsWith("pset.")) {
    const k = c.indexOf(".", 5);
    if (k >= 0 && k + 1 < c.length) return c;
  }
  throw new FiltroNonValido(`Campo sconosciuto: «${c}»`);
}

// gli spazi di Python (str.strip), che non sono proprio quelli di String.trim
const SPAZI = "[\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]*";
const BORDI = new RegExp(`^${SPAZI}|${SPAZI}$`, "g");
const NUMERO = /^[-+]?(\d+([.,]\d*)?|[.,]\d+)([eE][-+]?\d+)?$/;
const togliSpazi = (s: string): string => s.replace(BORDI, "");

export function numeroDi(v: unknown): number | null {
  if (typeof v === "number") return v;
  if (typeof v !== "string") return null;
  const s = togliSpazi(v);
  return NUMERO.test(s) ? Number(s.replace(",", ".")) : null;
}
/** Un numero scritto come lo scrive Python: «1e-05», non «0.00001». */
function scrivi(n: number): string {
  if (n !== 0 && Math.abs(n) < 1e-4) return n.toExponential().replace(/e([-+])(\d)$/, "e$10$2");
  return String(n);
}
function json(v: unknown): string {
  if (typeof v === "number") return scrivi(v);
  if (Array.isArray(v)) return `[${v.map(json).join(", ")}]`;
  if (v && typeof v === "object") return `{${Object.entries(v).map(([k, x]) => `${JSON.stringify(k)}: ${json(x)}`).join(", ")}}`;
  return JSON.stringify(v);
}
export function testoDi(v: unknown): string {
  if (v === true) return "vero";
  if (v === false) return "falso";
  if (typeof v === "number") return scrivi(v);
  return typeof v === "object" ? json(v) : String(v);
}
/** str.casefold: minuscole senza distinzioni di forma (ß = ss, ς = σ, µ = μ). */
function minuscole(s: string): string {
  // eslint-disable-next-line no-control-regex
  if (/^[\x00-\x7f]*$/.test(s)) return s.toLowerCase();
  let r = "";
  for (const c of s) r += c === "ı" ? c : c.toUpperCase().toLowerCase().replace(/ς/g, "σ");
  return r;
}
export const normale = (v: unknown): string => minuscole(togliSpazi(testoDi(v)));
const BOOLEANI: Record<string, string> = { true: "vero", ".t.": "vero", si: "vero", "sì": "vero", false: "falso", ".f.": "falso", no: "falso" };

/** Un valore con la sua forma da confrontare, calcolata una volta sola. */
export interface Cella {
  v: unknown;
  n?: number | null;
  t?: string;
}
const numeroCella = (c: Cella): number | null => (c.n === undefined ? (c.n = numeroDi(c.v)) : c.n);
const testoCella = (c: Cella): string => (c.t === undefined ? (c.t = normale(c.v)) : c.t);

/** La prova di un filtro sui valori che l'elemento ha nel campo (più d'uno per i materiali, nessuno se manca). */
export function condizione(f: Filtro, lente = false): (valori: Cella[]) => boolean {
  const campo = controllaCampo(f.campo, lente);
  const { op, valore } = f as { op: string; valore?: unknown };
  if (!OPERATORI.includes(op as Operatore)) throw new FiltroNonValido(`Confronto sconosciuto: «${op}»`);
  if (op === "esiste") return (x) => x.length > 0;
  if (op === "manca") return (x) => !x.length;
  if (valore === undefined || valore === null || valore === "" || typeof valore === "object") {
    throw new FiltroNonValido(`Manca il valore da confrontare con ${campo}`);
  }
  const n = numeroDi(valore);
  if (op === ">" || op === ">=" || op === "<" || op === "<=") {
    if (n === null) throw new FiltroNonValido(`${campo} ${op}: serve un numero`);
    const prova = { ">": (x: number) => x > n, ">=": (x: number) => x >= n, "<": (x: number) => x < n, "<=": (x: number) => x <= n }[op];
    return (x) => x.some((c) => {
      const y = numeroCella(c);
      return y !== null && prova(y);
    });
  }
  const cercato = normale(valore);
  if (op === "contiene") return (x) => x.some((c) => testoCella(c).includes(cercato));
  const logico = Object.hasOwn(BOOLEANI, cercato) ? BOOLEANI[cercato] : cercato;
  const margine = n === null ? 0 : 1e-9 * Math.max(1, Math.abs(n));
  const uguale = (c: Cella): boolean => {
    if (typeof c.v === "boolean") return testoDi(c.v) === logico;
    if (n !== null) {
      const y = numeroCella(c);
      if (y !== null) return Math.abs(y - n) <= margine;
    }
    return testoCella(c) === cercato;
  };
  return op === "=" ? (x) => x.some(uguale) : (x) => !x.some(uguale);
}

export function pianiPer(piani: PianoIndice[] | null | undefined): Map<unknown, string> {
  const nomi = new Map<unknown, string>();
  for (const p of piani ?? []) {
    const nome = p.nome || p.guid || String(p.id);
    if (p.id != null) nomi.set(p.id, nome);
    if (p.guid != null) nomi.set(p.guid, nome);
  }
  return nomi;
}
const presenti = (x: unknown[]): unknown[] =>
  x.filter((v) => v !== null && v !== undefined && v !== "" && !(Array.isArray(v) && !v.length));
const oggetto = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);

/** I valori del campo nell'elemento dell'indice; vuoto se manca. */
export function valoriDi(e: ElementoIndice, campo: string, piani: Map<unknown, string>): unknown[] {
  if (campo === "piano") {
    let p: unknown = e.piano;
    if (oggetto(p)) p = p.nome || p.guid;
    return Array.isArray(p) ? [] : presenti([piani.get(p) ?? p]);
  }
  if (campo === "materiale") {
    const m: unknown = e.materiali;
    const l = Array.isArray(m) ? m : m ? [m] : [];
    return presenti(l.map((x) => (oggetto(x) ? x.nome : x)));
  }
  if (campo.startsWith("pset.")) {
    const resto = campo.slice(5);
    const trovati: unknown[] = [];
    for (const nome in e.pset ?? {}) {
      const p = e.pset![nome];
      if (!oggetto(p)) continue;
      for (const inizio of [`${nome}.`, "*."]) {
        if (!resto.startsWith(inizio) || !Object.hasOwn(p, resto.slice(inizio.length))) continue;
        const v = p[resto.slice(inizio.length)];
        if (Array.isArray(v)) trovati.push(...v);
        else trovati.push(v);
        break;
      }
    }
    return presenti(trovati);
  }
  if (campo.startsWith("quantita.")) {
    const nome = campo.slice(9);
    const q = (e.quantita ?? {}) as Record<string, unknown>;
    if (Object.hasOwn(q, nome) && !oggetto(q[nome])) return presenti([q[nome]]);
    const trovati: unknown[] = [];
    for (const gruppo in q) {
      const dentro = q[gruppo];
      if (!oggetto(dentro)) continue;
      if (Object.hasOwn(dentro, nome)) trovati.push(dentro[nome]);
      else if (nome.startsWith(`${gruppo}.`) && Object.hasOwn(dentro, nome.slice(gruppo.length + 1))) trovati.push(dentro[nome.slice(gruppo.length + 1)]);
    }
    return presenti(trovati);
  }
  return presenti([(e as unknown as Record<string, unknown>)[campo]]);
}

/** Più regole su molti elementi: i valori di ogni campo si leggono e si normalizzano una volta sola. */
export class Valutatore {
  readonly #colonne = new Map<string, Cella[][]>();
  readonly #piani: Map<unknown, string>;

  /** [altri]: i valori dei campi che l'indice non ha (CAMPI_LENTE); senza, quei campi non sono ammessi. */
  constructor(private readonly elementi: readonly ElementoIndice[], piani: PianoIndice[] | null | undefined,
    private readonly altri?: (campo: string, i: number) => unknown[]) {
    this.#piani = pianiPer(piani);
  }
  colonna(campo: string): Cella[][] {
    let c = this.#colonne.get(campo);
    if (c) return c;
    const note = new Map<unknown, Cella>(); // valori ripetuti: una cella sola
    const proprio = !!this.altri && Object.hasOwn(CAMPI_LENTE, campo);
    c = this.elementi.map((e, i) => (proprio ? presenti(this.altri!(campo, i)) : valoriDi(e, campo, this.#piani)).map((v) => {
      let x = note.get(v);
      if (!x) note.set(v, (x = { v }));
      return x;
    }));
    this.#colonne.set(campo, c);
    return c;
  }
  prova(filtri: readonly Filtro[], modo: "tutti" | "uno" = "tutti"): (i: number) => boolean {
    const prove = filtri.map((f) => {
      const p = condizione(f, !!this.altri);
      const c = this.colonna(controllaCampo(f.campo, !!this.altri));
      return (i: number) => p(c[i]);
    });
    if (!prove.length) return () => true;
    return modo === "uno" ? (i) => prove.some((p) => p(i)) : (i) => prove.every((p) => p(i));
  }
}
