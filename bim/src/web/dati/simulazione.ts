/**
 * Simulazione 4D: lo stato di ogni elemento a una data. Le regole sono quelle di common/bim/simulazione.py (che fa testo): i casi di
 * tests/dati/simulazione_casi.json provano i due insieme, chi cambia una regola qui la cambia anche là.
 *
 * Le date sono testi AAAA-MM-GG, che si confrontano come testi. Gli importi arrivano già calcolati, un valore per giorno.
 */
import type { Filtro } from "../tipi";
import { SPENTE_ALL_APERTURA, chiaveClasse } from "./classi_it";
import { aggiungi, type Insieme, type Modello, quanti } from "./modello";
import type { Colorazione, VoceLegenda } from "./scena";

export type TipoAttivita = "costruzione" | "demolizione" | "provvisorio" | "solo_tempo";
export const TIPI: Record<TipoAttivita, string> = { costruzione: "Costruzione", demolizione: "Demolizione", provvisorio: "Opera provvisoria", solo_tempo: "Solo tempo" };
export type Stato = "non_iniziato" | "in_corso" | "in_demolizione" | "in_uso" | "presente" | "tolto" | "esistente" | "senza_date" | "senza_attivita";
/** colore null: l'aspetto del modello */
export const ASPETTO: Record<Stato, { nome: string; colore: string | null }> = {
  in_corso: { nome: "In corso", colore: "#257de0" },
  in_demolizione: { nome: "In demolizione", colore: "#ec4647" },
  in_uso: { nome: "Opera provvisoria presente", colore: "#6a4ce2" },
  presente: { nome: "Finito", colore: null },
  esistente: { nome: "Esistente, da demolire", colore: null },
  non_iniziato: { nome: "Non ancora iniziato", colore: "#8a8f98" },
  tolto: { nome: "Demolito o rimosso", colore: "#8a8f98" },
  senza_date: { nome: "Attività senza date", colore: "#b08d57" },
  senza_attivita: { nome: "Senza attività", colore: "#a9adb5" },
};
export type EsitoConfronto = "indietro" | "in_linea" | "avanti";
export const CONFRONTO: Record<EsitoConfronto, { nome: string; colore: string | null }> = {
  indietro: { nome: "Attività indietro", colore: "#ec4647" }, avanti: { nome: "Attività avanti", colore: "#008a17" }, in_linea: { nome: "Attività in linea", colore: null },
};
export const ORIGINE = "simulazione";
const TRASPARENTE = 0.12;

export interface Attivita {
  id: string;
  codice: string;
  nome: string;
  livello: number;
  gruppo: boolean;
  padre_id: string | null;
  inizio: string | null;
  fine: string | null;
  cardine: boolean;
  /** solo per chi legge il cronoprogramma */
  avanzamento?: string;
  /** solo per chi legge anche la contabilità */
  importo?: string | null;
}
export interface ElementiModello {
  versione: string;
  filtri: Filtro[];
  modo: "tutti" | "uno";
  da_regola: string[];
  a_mano: string[];
  errore: string | null;
  n_persi: number;
  persi: { guid: string; nome: string | null }[];
}
export interface Collegamento {
  id: string;
  attivita_id: string;
  tipo: TipoAttivita;
  da_controllare: string | null;
  modelli: ElementiModello[];
  altri_modelli: string[];
}
export interface Perso { id: string; codice: string; nome: string; tipo: TipoAttivita; motivo: string; scelti: number; regole: number }
/** GET /simulazione/<contratto> (api/src/routers/bim_simulazione.py) */
export interface Simulazione {
  contratto: { id: number; codice: string | null; titolo: string | null };
  versione: number;
  permessi: { cronoprogramma: boolean; importi: boolean; collega: boolean };
  cronoprogramma: { id: string; numero: number; nome: string; modificato_il: string | null } | null;
  oggi: string;
  dal: string | null;
  al: string | null;
  attivita: Attivita[];
  attivita_non_collegate: number;
  collegamenti: Collegamento[];
  persi: Perso[];
  da_confermare: number;
  economia?: { dal: string | null; previsto: string[]; sal: { data: string; numero: number; importo: string }[]; avvisi: string[] };
}

// ---- date -------------------------------------------------------------------------------------------
const GIORNO = 86_400_000;
const ms = (d: string): number => Date.parse(`${d}T00:00:00Z`);
const iso = (n: number): string => new Date(n).toISOString().slice(0, 10);
export const piuGiorni = (d: string, n: number): string => iso(ms(d) + n * GIORNO);
export const giorniFra = (a: string, b: string): number => Math.round((ms(b) - ms(a)) / GIORNO);
export const dataValida = (d: string): boolean => /^\d{4}-\d{2}-\d{2}$/.test(d) && !Number.isNaN(ms(d)) && iso(ms(d)) === d;
export const dataIt = (d: string | null): string => (d ? `${d.slice(8)}/${d.slice(5, 7)}/${d.slice(0, 4)}` : "–");
export type Passo = "giorno" | "settimana" | "mese";
/** Il passo dopo (o prima, con verso -1). Il mese torna allo stesso giorno, o all'ultimo del mese se è più corto. */
export function avanza(d: string, passo: Passo, verso: 1 | -1 = 1): string {
  if (passo !== "mese") return piuGiorni(d, verso * (passo === "giorno" ? 1 : 7));
  const [a, m, g] = d.split("-").map(Number);
  const ultimo = new Date(Date.UTC(a, m + verso, 0)).getUTCDate();
  return iso(Date.UTC(a, m - 1 + verso, Math.min(g, ultimo)));
}
/** Dalla vigilia dei lavori al giorno dopo l'ultimo, allungato fino all'ultimo SAL. */
export function periodo(s: Simulazione): { dal: string; al: string } | null {
  if (!s.dal || !s.al) return null;
  const sal = s.economia?.sal.at(-1)?.data ?? "";
  const dopo = piuGiorni(s.al, 1);
  return { dal: piuGiorni(s.dal, -1), al: sal > dopo ? sal : dopo };
}

// ---- stato ------------------------------------------------------------------------------------------
export type Tempi = [TipoAttivita, string | null, string | null];

export function stato(attivita: readonly Tempi[], giorno: string): Stato {
  const vere = attivita.filter((a) => a[0] !== "solo_tempo");
  if (!vere.length) return "senza_attivita";
  const datate = vere.filter((a): a is [TipoAttivita, string, string] => !!a[1] && !!a[2]);
  if (!datate.length) return "senza_date";
  const ora = datate.filter(([, i, f]) => i <= giorno && giorno <= f).map(([t]) => t);
  if (ora.length) return ora.includes("demolizione") ? "in_demolizione" : ora.includes("costruzione") ? "in_corso" : "in_uso";
  const finite = datate.filter(([t, , f]) => f < giorno && t !== "provvisorio");
  if (finite.length) {
    const ultima = finite.reduce((m, [, , f]) => (f > m ? f : m), "");
    return finite.some(([t, , f]) => f === ultima && t === "demolizione") ? "tolto" : "presente";
  }
  if (datate.some(([, , f]) => f < giorno)) return datate.some(([t]) => t === "costruzione") ? "non_iniziato" : "tolto";
  const prima = datate.reduce((m, [, i]) => (i < m ? i : m), "9999");
  return datate.filter(([, i]) => i === prima).every(([t]) => t === "demolizione") ? "esistente" : "non_iniziato";
}
export type StatoAttivita = "senza_date" | "non_iniziata" | "in_corso" | "finita";
export const statoAttivita = (a: Attivita, giorno: string): StatoAttivita =>
  !a.inizio || !a.fine ? "senza_date" : giorno < a.inizio ? "non_iniziata" : giorno > a.fine ? "finita" : "in_corso";
/** Percentuale di tempo trascorsa a tutto il giorno. */
export function previsto(a: Pick<Attivita, "inizio" | "fine">, giorno: string): number | null {
  if (!a.inizio || !a.fine) return null;
  if (giorno < a.inizio) return 0;
  if (giorno >= a.fine) return 100;
  return (100 * (giorniFra(a.inizio, giorno) + 1)) / (giorniFra(a.inizio, a.fine) + 1);
}
/** null: non si può dire (senza date, giorno futuro, o avanzamento non visibile) */
export function confronto(a: Pick<Attivita, "inizio" | "fine" | "avanzamento">, giorno: string, oggi: string): EsitoConfronto | null {
  const p = previsto(a, giorno);
  if (giorno > oggi || p === null || a.avanzamento === undefined) return null;
  const d = Number(a.avanzamento) - p;
  return d < -1 ? "indietro" : d > 1 ? "avanti" : "in_linea";
}

// ---- importi ----------------------------------------------------------------------------------------
/** L'importo previsto a tutto il giorno, letto dalla curva del cronoprogramma: qui non si calcola niente. */
export function previstoEuro(e: Simulazione["economia"], giorno: string): string | null {
  if (!e?.dal || !e.previsto.length) return null;
  const n = giorniFra(e.dal, giorno);
  return e.previsto[Math.max(0, Math.min(e.previsto.length - 1, n))];
}
export const salAllaData = (e: Simulazione["economia"], giorno: string) => e?.sal.findLast((x) => x.data <= giorno) ?? null;

// ---- scena ------------------------------------------------------------------------------------------
/** Elementi con le stesse attività: hanno sempre lo stesso stato, così a ogni data si calcola una volta per gruppo. */
interface Gruppo { attivita: string[]; tempi: Tempi[]; elementi: Insieme; n: number }
export interface OpzioniVista { trasparenti: boolean; confronto: boolean }
export interface Fotogramma {
  colorazione: Colorazione;
  /** elementi disegnati per stato */
  stati: Map<Stato, Insieme>;
  /** solo con il confronto: elementi per esito della loro attività */
  esiti: Map<EsitoConfronto, Insieme>;
}

export class Simulatore {
  readonly attivita: Map<string, Attivita>;
  readonly tipi: Map<string, TipoAttivita>;
  readonly #gruppi: Gruppo[];
  readonly #di = new Map<string, Map<number, Gruppo>>();
  /** elementi disegnati per attività nei modelli aperti */
  readonly quanti = new Map<string, number>();
  /** l'ultimo fotogramma vale ancora se nessun gruppo cambia stato */
  #ultimo: { chiave: string; f: Fotogramma } | null = null;

  constructor(private readonly dati: Simulazione, modelli: Iterable<Modello>) {
    this.attivita = new Map(dati.attivita.map((a) => [a.id, a]));
    this.tipi = new Map(dati.collegamenti.map((c) => [c.attivita_id, c.tipo]));
    const gruppi = new Map<string, Gruppo>();
    const gruppo = (ids: string[]): Gruppo => {
      const k = ids.join();
      let g = gruppi.get(k);
      if (!g) {
        gruppi.set(k, (g = { attivita: ids, elementi: new Map(), n: 0,
          tempi: ids.map((x) => [this.tipi.get(x)!, this.attivita.get(x)?.inizio ?? null, this.attivita.get(x)?.fine ?? null]) }));
      }
      return g;
    };
    for (const m of modelli) {
      const di = new Map<number, string[]>();
      for (const c of dati.collegamenti) {
        if (c.tipo === "solo_tempo") continue;
        const x = c.modelli.find((y) => y.versione === m.id);
        if (!x) continue;
        const posizioni = new Set<number>();
        for (const guid of [...x.da_regola, ...x.a_mano]) {
          const i = m.posizioneGuid(guid);
          if (i !== undefined) posizioni.add(i);
        }
        const disegnati = m.disegnabili(posizioni); // un insieme (scala, facciata) porta con sé le sue parti
        this.quanti.set(c.attivita_id, (this.quanti.get(c.attivita_id) ?? 0) + disegnati.size);
        for (const i of disegnati) {
          const l = di.get(i);
          if (l) l.push(c.attivita_id);
          else di.set(i, [c.attivita_id]);
        }
      }
      const per = new Map<number, Gruppo>();
      this.#di.set(m.id, per);
      for (let i = 0; i < m.elementi.length; i++) {
        if (!m.geometria[i]) continue;
        const ids = di.get(i);
        if (!ids && SPENTE_ALL_APERTURA.has(chiaveClasse(m.elementi[i].classe))) continue; // locali e fori non si costruiscono
        const g = gruppo(ids ?? []);
        aggiungi(g.elementi, m.id, i);
        g.n++;
        per.set(i, g);
      }
    }
    this.#gruppi = [...gruppi.values()];
  }
  /** Le attività di un elemento, con il suo stato alla data. */
  elemento(modello: string, i: number, giorno: string): { attivita: Attivita[]; stato: Stato } | null {
    const g = this.#di.get(modello)?.get(i);
    return g ? { attivita: g.attivita.flatMap((x) => this.attivita.get(x) ?? []), stato: stato(g.tempi, giorno) } : null;
  }
  /** Attività da collegare che nei modelli aperti non hanno elementi; [altrove]: ne hanno in un modello non aperto. */
  senzaElementi(): { attivita: Attivita; altrove: string[] }[] {
    const c = new Map(this.dati.collegamenti.map((x) => [x.attivita_id, x]));
    return this.dati.attivita.filter((a) => !a.gruppo && this.tipi.get(a.id) !== "solo_tempo" && !this.quanti.get(a.id))
      .map((a) => ({ attivita: a, altrove: c.get(a.id)?.altri_modelli ?? [] }));
  }
  fotogramma(giorno: string, o: OpzioniVista): Fotogramma {
    const stati = this.#gruppi.map((g) => stato(g.tempi, giorno));
    const esiti = this.#gruppi.map((g) => (o.confronto ? this.#esito(g, giorno) : null));
    const chiave = `${stati.join()}|${esiti.join()}|${o.trasparenti}`;
    if (this.#ultimo?.chiave === chiave) return this.#ultimo.f;
    const per = new Map<Stato, Insieme>();
    const perEsito = new Map<EsitoConfronto, Insieme>();
    const colorati = new Map<string, VoceLegenda>();
    const metti = (dove: Insieme, g: Gruppo) => {
      for (const [m, s] of g.elementi) {
        const x = dove.get(m);
        if (!x) dove.set(m, new Set(s));
        else for (const i of s) x.add(i);
      }
    };
    this.#gruppi.forEach((g, k) => {
      const s = stati[k];
      const e = esiti[k];
      if (!per.has(s)) per.set(s, new Map());
      metti(per.get(s)!, g);
      if (e) {
        if (!perEsito.has(e)) perEsito.set(e, new Map());
        metti(perEsito.get(e)!, g);
      }
      // con il confronto restano i colori di chi è indietro o avanti; un'attività avanti prima del tempo si vede
      const aspetto = o.confronto && e && s !== "tolto" && (s !== "non_iniziato" || e === "avanti") ? CONFRONTO[e]
        : o.confronto && ["in_corso", "in_demolizione", "in_uso"].includes(s) ? { nome: ASPETTO[s].nome, colore: null } : ASPETTO[s];
      const nascosto = s === "tolto" || (s === "non_iniziato" && aspetto === ASPETTO.non_iniziato);
      if (!aspetto.colore) return;
      let v = colorati.get(aspetto.nome);
      if (!v) {
        colorati.set(aspetto.nome, (v = { etichetta: aspetto.nome, colore: aspetto.colore, elementi: new Map(), quanti: 0,
          opacita: !nascosto ? 1 : s === "non_iniziato" && o.trasparenti ? TRASPARENTE : 0 }));
      }
      metti(v.elementi, g);
      v.quanti += g.n;
    });
    const f: Fotogramma = { stati: per, esiti: perEsito, colorazione: { origine: ORIGINE, titolo: "simulazione dei lavori", voci: [...colorati.values()] } };
    this.#ultimo = { chiave, f };
    return f;
  }
  /** Con più attività conta la peggiore: basta che una sia indietro. */
  #esito(g: Gruppo, giorno: string): EsitoConfronto | null {
    const e = g.attivita.map((x) => (this.attivita.has(x) ? confronto(this.attivita.get(x)!, giorno, this.dati.oggi) : null));
    return e.includes("indietro") ? "indietro" : e.includes("avanti") ? "avanti" : e.includes("in_linea") ? "in_linea" : null;
  }
}
export const conta = (m: Map<unknown, Insieme>, k: unknown): number => quanti(m.get(k) ?? new Map());
