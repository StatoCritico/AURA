import { api } from "../api";
import { valoreLeggibile } from "../pannelli/proprieta";
import type { DatiLente, Filtro, RegolaLente, Verifica } from "../tipi";
import { messaggioErrore, numero } from "../ui/dom";
import { nomeClasse, nomeDisciplina } from "./classi_it";
import { SCALA, TINTE } from "./colori";
import { CAMPI_LENTE, type Cella, condizione, controllaCampo, FiltroNonValido, normale, numeroDi, senzaValore, testoDi, Valutatore } from "./filtri";
import { aggiungi, type Insieme, type Modello, vuoto } from "./modello";
import type { Colorazione, LenteAttiva, Scena, VoceLegenda } from "./scena";
import { nomeCampo } from "./valori";

/**
 * Lenti: regole ordinate che danno un colore agli elementi (progettazione/aura_bim_2.md). Vince la prima regola che
 * vale; chi non risponde a nessuna prende l'aspetto di `altri`. Le usano il pannello Lenti, le viste salvate, le
 * segnalazioni e le tavole.
 */
export const MASSIMO_REGOLE = 60;
export const MASSIMO_FILTRI = 30;
const ALTRI_GRIGI = "#c9ccd1";
export const TRATTAMENTI = {
  proprio: { testo: "con il loro colore", altri: { colore: null, opacita: 1 } },
  grigio: { testo: "in grigio", altri: { colore: ALTRI_GRIGI, opacita: 1 } },
  trasparenti: { testo: "trasparenti", altri: { colore: null, opacita: 0.12 } },
  nascosti: { testo: "nascosti", altri: { colore: null, opacita: 0 } },
} as const satisfies Record<string, { testo: string; altri: DatiLente["altri"] }>;
export type Trattamento = keyof typeof TRATTAMENTI;
export const trattamentoDi = (a: DatiLente["altri"]): Trattamento | null =>
  (Object.keys(TRATTAMENTI) as Trattamento[]).find((k) => TRATTAMENTI[k].altri.colore === a.colore && TRATTAMENTI[k].altri.opacita === a.opacita) ?? null;

export interface VoceLente extends VoceLegenda {
  /** posizione della regola nella lente */
  regola: number;
  /** elementi dell'indice che rispondono alla regola (come in Esplora), anche se presi da una regola prima o senza geometria */
  rispondono: number;
}

const COLORE = /^#[0-9a-f]{6}$/i;
/** Controlla e mette in ordine il contenuto di una lente (stesse regole di common/bim/lenti.py). */
export function controllaDati(x: unknown): DatiLente {
  const o = x as Partial<DatiLente> | null;
  if (!o || typeof o !== "object" || Array.isArray(o) || o.formato !== 1 || !Array.isArray(o.regole)) throw new Error("Non è una lente di AURA, o è di una versione più nuova.");
  if (o.regole.length > MASSIMO_REGOLE) throw new Error(`Troppe regole: al massimo ${MASSIMO_REGOLE}.`);
  const opacita = (v: unknown, dove: string): number => {
    if (typeof v !== "number" || !(v >= 0 && v <= 1)) throw new Error(`${dove}: l'opacità va da 0 a 1.`);
    return v;
  };
  const regole = o.regole.map((r: Partial<RegolaLente> | null, i): RegolaLente => {
    const nome = String(r?.nome ?? "").trim().slice(0, 200) || `Regola ${i + 1}`;
    if (!r || typeof r !== "object" || !Array.isArray(r.filtri) || r.filtri.length > MASSIMO_FILTRI) throw new Error(`${nome}: i filtri non si leggono.`);
    if (typeof r.colore !== "string" || !COLORE.test(r.colore)) throw new Error(`${nome}: il colore deve essere come #1f4e79.`);
    if (r.modo !== undefined && r.modo !== "tutti" && r.modo !== "uno") throw new Error(`${nome}: i filtri valgono «tutti» o «uno».`);
    const filtri = r.filtri.map((f): Filtro => {
      try {
        condizione({ ...f, op: f?.op ?? "=" }, true);
      } catch (e) {
        throw new Error(`${nome}: ${messaggioErrore(e)}`);
      }
      const campo = controllaCampo(f.campo, true);
      const op = f.op ?? "=";
      if (campo.length > 500 || (typeof f.valore === "string" && f.valore.length > 1000)) throw new Error(`${nome}: filtro troppo lungo.`);
      return senzaValore(op) ? { campo, op } : { campo, op, valore: f.valore };
    });
    return { nome, filtri, modo: r.modo ?? "tutti", colore: r.colore.toLowerCase(), opacita: opacita(r.opacita ?? 1, nome), ...(r.spenta ? { spenta: true } : {}) };
  });
  const a = o.altri ?? { colore: null, opacita: 1 };
  if (typeof a !== "object" || (a.colore != null && !(typeof a.colore === "string" && COLORE.test(a.colore)))) throw new Error("Altri elementi: il colore deve essere come #1f4e79.");
  return { formato: 1, regole, altri: { colore: a.colore?.toLowerCase() ?? null, opacita: opacita(a.opacita ?? 1, "Altri elementi") } };
}

// ---- campi che non stanno nell'indice ----------------------------------------------------------------------
interface EsitiVerifica {
  /** versione → GUID → valori */
  per: Map<string, Map<string, string[]>>;
  /** verifiche da cui vengono gli esiti */
  fonti: { titolo: string; quando: string }[];
  /** versioni aperte senza una verifica salvata di questo tipo: per loro il controllo non è eseguito */
  senza: string[];
  chiave: string;
}
type CampoVerifica = "verifica.ids" | "verifica.interferenze";
const TIPI: Record<CampoVerifica, "ids" | "clash"> = { "verifica.ids": "ids", "verifica.interferenze": "clash" };
const lette = new WeakMap<Scena, Partial<Record<CampoVerifica, EsitiVerifica>>>();

export const NON_SUPERATO = "non superato";
export const esitiLetti = (scena: Scena, campo: CampoVerifica): EsitiVerifica | null => lette.get(scena)?.[campo] ?? null;
const usa = (d: DatiLente, campo: string): boolean => d.regole.some((r) => !r.spenta && r.filtri.some((f) => f.campo === campo));

/**
 * Legge ciò che alla lente serve e che non è nei modelli: gli esiti dell'ultima verifica salvata. Va chiamata (e attesa)
 * prima di `applicaLente` e `coloriLente`; per le lenti che non ne hanno bisogno non fa niente. [di_nuovo]: rilegge
 * anche se li ha già.
 */
export async function preparaLente(scena: Scena, lente: Lente, di_nuovo = false): Promise<void> {
  const versioni = [...scena.modelli.keys()].sort();
  const chiave = versioni.join();
  for (const campo of Object.keys(TIPI) as CampoVerifica[]) {
    if (!usa(datiDi(lente), campo)) continue;
    if (!di_nuovo && lette.get(scena)?.[campo]?.chiave === chiave) continue;
    const tipo = TIPI[campo];
    const elenco = (await api.verifiche(null, tipo)).filter((v) => v.tipo === tipo && v.stato !== "in_coda" && v.stato !== "in_corso" && v.stato !== "errore")
      .sort((a, b) => String(b.creato_il ?? "").localeCompare(String(a.creato_il ?? "")));
    const da = new Map<string, Set<string>>();
    const senza: string[] = [];
    for (const v of versioni) {
      const x = elenco.find((y) => y.versioni?.includes(v));
      if (!x) senza.push(v);
      else da.set(x.id, (da.get(x.id) ?? new Set()).add(v));
    }
    const esiti: EsitiVerifica = { per: new Map(), fonti: [], senza, chiave };
    for (const [id, quali] of da) {
      const v = await api.verifica(id);
      esiti.fonti.push({ titolo: v.titolo, quando: v.creato_il ? new Date(v.creato_il).toLocaleDateString("it-IT") : "" });
      leggiEsiti(v, quali, esiti.per);
    }
    lette.set(scena, { ...lette.get(scena), [campo]: esiti });
  }
}
function leggiEsiti(v: Verifica, quali: Set<string>, per: EsitiVerifica["per"]): void {
  const metti = (versione: unknown, guid: unknown, valore: string) => {
    if (typeof versione !== "string" || typeof guid !== "string" || !quali.has(versione)) return;
    let m = per.get(versione);
    if (!m) per.set(versione, (m = new Map()));
    const x = m.get(guid);
    if (!x) m.set(guid, [valore]);
    else if (!x.includes(valore)) x.push(valore);
  };
  for (const e of (Array.isArray(v.esiti) ? v.esiti : []) as Record<string, unknown>[]) {
    if (v.tipo === "ids") metti(e.versione ?? (v.versioni?.length === 1 ? v.versioni[0] : null), e.guid, e.superato === true ? "superato" : NON_SUPERATO);
    else for (const lato of [e.a, e.b] as ({ versione?: string; modello?: number | string; guid?: string } | undefined)[]) {
      if (lato) metti(lato.versione ?? (typeof lato.modello === "number" ? v.versioni?.[lato.modello] : lato.modello), lato.guid, String(e.stato ?? "nuovo"));
    }
  }
}
function valutatore(scena: Scena, m: Modello): Valutatore {
  return new Valutatore(m.elementi, m.piani, (campo, i) => {
    if (campo === "disciplina") return [m.disciplina];
    if (campo === "modello") return [m.titolo];
    return lette.get(scena)?.[campo as CampoVerifica]?.per.get(m.id)?.get(m.elementi[i].guid) ?? [];
  });
}

// ---- calcolo -------------------------------------------------------------------------------------------------
/** Il contenuto di una lente, o una lente intera (salvata, pronta o accesa). */
export type Lente = DatiLente | { dati: DatiLente; titolo?: string; id?: string | null };
export const datiDi = (l: Lente): DatiLente => ("dati" in l ? l.dati : l);

/**
 * Chi prende ogni regola, già assegnato a una sola, e il conto di chi risponde. Un insieme senza geometria sua (una
 * scala) dà il colore alle sue parti, ma solo a quelle che non rispondono da sé a nessuna regola.
 */
function assegna(scena: Scena, dati: DatiLente): { elementi: Insieme; rispondono: number; quanti: number }[] {
  const r = dati.regole.map(() => ({ elementi: new Map() as Insieme, rispondono: 0, quanti: 0 }));
  for (const m of scena.modelli.values()) {
    const v = valutatore(scena, m);
    const presi = new Uint8Array(m.elementi.length);
    const insiemi: [number, number][] = [];
    const prendi = (k: number, i: number) => {
      if (presi[i]) return;
      presi[i] = 1;
      aggiungi(r[k].elementi, m.id, i);
      r[k].quanti++;
    };
    dati.regole.forEach((regola, k) => {
      if (regola.spenta) return;
      let prova: (i: number) => boolean;
      try {
        prova = v.prova(regola.filtri, regola.modo);
      } catch (e) {
        if (e instanceof FiltroNonValido) return; // regola da finire di scrivere: per ora non vale
        throw e;
      }
      for (let i = 0; i < m.elementi.length; i++) {
        // senza GUID: disegnato ma non nell'indice, e per Esplora non esiste
        if (!m.elementi[i].guid || !prova(i)) continue;
        r[k].rispondono++;
        if (m.geometria[i]) prendi(k, i);
        if (m.contenutoDi.has(i)) insiemi.push([k, i]);
      }
    });
    for (const [k, i] of insiemi) for (const j of m.contenutoDi.get(i)!) prendi(k, j);
  }
  return r;
}
/** La colorazione che corrisponde alla lente, con la legenda e i conteggi. */
export function calcolaLente(scena: Scena, lente: Lente): Colorazione & { voci: VoceLente[]; lente: LenteAttiva } {
  const dati = datiDi(lente);
  const id = "dati" in lente ? lente.id ?? null : null;
  const titolo = ("dati" in lente ? lente.titolo : "") || "senza nome";
  const voci = assegna(scena, dati).flatMap((x, k): VoceLente[] => {
    const r = dati.regole[k];
    return r.spenta ? [] : [{ etichetta: r.nome, colore: r.colore, opacita: r.opacita, elementi: x.elementi, quanti: x.quanti, rispondono: x.rispondono, regola: k }];
  });
  return { origine: `lente:${id ?? ""}`, titolo: `lente «${titolo}»`, voci, altri: dati.altri, lente: { id, titolo, dati } };
}
/** Accende la lente nella scena. Se usa gli esiti delle verifiche, prima `await preparaLente(scena, lente)`. */
export function applicaLente(scena: Scena, lente: Lente): void {
  scena.colora(calcolaLente(scena, lente));
}
/**
 * Colore → elementi, senza toccare la scena (tavole). Gli altri elementi ci sono solo se la lente dà loro un colore;
 * chi la lente nasconde (opacità 0) non c'è: vedi `nascostiLente`.
 */
export function coloriLente(scena: Scena, lente: Lente): Map<string, Insieme> {
  const dati = datiDi(lente);
  const colori = new Map<string, Insieme>();
  const metti = (colore: string, s: Insieme) => {
    let x = colori.get(colore);
    if (!x) colori.set(colore, (x = new Map()));
    for (const [id, y] of s) for (const i of y) aggiungi(x, id, i);
  };
  const presi = assegna(scena, dati);
  presi.forEach((x, k) => {
    if (dati.regole[k].opacita > 0 && !vuoto(x.elementi)) metti(dati.regole[k].colore, x.elementi);
  });
  if (dati.altri.colore && dati.altri.opacita > 0) metti(dati.altri.colore, resto(scena, presi));
  return colori;
}
/** Gli elementi che la lente non fa vedere. */
export function nascostiLente(scena: Scena, lente: Lente): Insieme {
  const dati = datiDi(lente);
  const presi = assegna(scena, dati);
  const s: Insieme = dati.altri.opacita === 0 ? resto(scena, presi) : new Map();
  presi.forEach((x, k) => {
    if (dati.regole[k].opacita === 0) for (const [id, y] of x.elementi) for (const i of y) aggiungi(s, id, i);
  });
  return s;
}
function resto(scena: Scena, presi: { elementi: Insieme }[]): Insieme {
  const s: Insieme = new Map();
  for (const m of scena.modelli.values()) {
    for (let i = 0; i < m.elementi.length; i++) if (m.geometria[i] && !presi.some((x) => x.elementi.get(m.id)?.has(i))) aggiungi(s, m.id, i);
  }
  return s;
}

// ---- proposte e lenti pronte -----------------------------------------------------------------------------------
/** Massimo di regole proposte: oltre, i valori meno frequenti finiscono in «Altri valori». */
const MASSIMO_PROPOSTE = 24;
/** Le otto tinte dei grafici, poi le stesse più scure e più chiare. */
export function tinta(k: number): string {
  const base = TINTE[k % TINTE.length];
  const giro = Math.floor(k / TINTE.length) % 3;
  if (!giro) return base;
  const verso = giro === 1 ? 0 : 255;
  return `#${[1, 3, 5].map((i) => Math.round(parseInt(base.slice(i, i + 2), 16) * 0.55 + verso * 0.45).toString(16).padStart(2, "0")).join("")}`;
}
const regola = (nome: string, filtri: Filtro[], colore: string, altro: Partial<RegolaLente> = {}): RegolaLente =>
  ({ nome: nome.slice(0, 200), filtri, modo: "tutti", colore, opacita: 1, ...altro });

/** Una regola per ogni valore del campo nei modelli aperti; grandezze con molti valori: cinque fasce. */
export function proponiRegole(scena: Scena, campo: string): { regole: RegolaLente[]; fasce: boolean; esclusi: number } {
  const valori = new Map<string, { c: Cella; n: number }>();
  let numerico = true;
  for (const m of scena.modelli.values()) {
    const colonna = valutatore(scena, m).colonna(campo);
    for (let i = 0; i < colonna.length; i++) {
      if (!m.elementi[i].guid || !(m.geometria[i] || m.contenutoDi.has(i))) continue;
      for (const c of colonna[i]) {
        if (typeof c.v !== "number") numerico = false;
        // «12» e «012» per «=» sono lo stesso numero: una regola sola
        const k = numeroDi(c.v)?.toPrecision(9) ?? c.t ?? (c.t = normale(c.v));
        const x = valori.get(k);
        if (x) x.n++;
        else valori.set(k, { c, n: 1 });
      }
    }
  }
  if (numerico && valori.size > TINTE.length) {
    const tutti = [...valori.values()].map((x) => x.c.v as number);
    const min = tutti.reduce((a, b) => Math.min(a, b));
    const max = tutti.reduce((a, b) => Math.max(a, b));
    const limiti = SCALA.map((_, k) => min + ((max - min) * k) / SCALA.length);
    return { fasce: true, esclusi: 0, regole: SCALA.map((colore, k) => {
      const ultima = k === SCALA.length - 1;
      const a = ultima ? max : limiti[k + 1];
      return regola(`${numero(limiti[k], 2)} – ${numero(a, 2)}`, [{ campo, op: ">=", valore: limiti[k] }, { campo, op: ultima ? "<=" : "<", valore: a }], colore);
    }) };
  }
  const ordinati = [...valori.values()].sort((a, b) => b.n - a.n || testoDi(a.c.v).localeCompare(testoDi(b.c.v), "it", { numeric: true }));
  const presi = ordinati.slice(0, MASSIMO_PROPOSTE);
  const regole = presi.map((x, k) => regola(nomeValore(campo, x.c.v), [{ campo, op: "=", valore: valoreFiltro(x.c.v) }], tinta(k)));
  const esclusi = ordinati.length - presi.length;
  if (esclusi) regole.push(regola(`Altri ${numero(esclusi)} valori`, [{ campo, op: "esiste" }], "#8a8f98"));
  return { regole, fasce: false, esclusi };
}
const valoreFiltro = (v: unknown): string | number => (typeof v === "number" ? v : testoDi(v).slice(0, 1000));
const nomeValore = (campo: string, v: unknown): string =>
  campo === "classe" ? nomeClasse(String(v)) : campo === "disciplina" ? nomeDisciplina(String(v)) : valoreLeggibile(v);

/** Una lente al volo dai valori di una proprietà (anche dal pannello Colora). */
export function lentePer(scena: Scena, campo: string): { titolo: string; dati: DatiLente; fasce: boolean; esclusi: number } {
  const { regole, fasce, esclusi } = proponiRegole(scena, campo);
  return { titolo: `Per ${nomeLente(campo).toLowerCase()}`, dati: { formato: 1, regole, altri: { ...TRATTAMENTI.grigio.altri } }, fasce, esclusi };
}
export const nomeLente = (campo: string): string => (Object.hasOwn(CAMPI_LENTE, campo) ? CAMPI_LENTE[campo] : nomeCampo(campo));

export interface LentePronta {
  id: string;
  titolo: string;
  descrizione: string;
  /** perché adesso non si può usare; null = si può */
  manca(scena: Scena): string | null;
  /** [campo]: la proprietà scelta, per le lenti che la chiedono */
  crea(scena: Scena, campo?: string): DatiLente;
  /** chiede una proprietà */
  chiede?: boolean;
}
const STATO = "pset.*.Status";
const fase = (nome: string, valori: string[], colore: string): RegolaLente =>
  regola(nome, valori.map((valore): Filtro => ({ campo: STATO, op: "=", valore })), colore, { modo: "uno" });
const MANCANTI = "pronta:mancanti";
/** Lenti sempre pronte: si calcolano sui modelli aperti e non si modificano (si duplicano). */
export const PRONTE: LentePronta[] = [
  {
    id: MANCANTI, titolo: "Dati mancanti", chiede: true, descrizione: "In rosso gli elementi senza la proprietà che scegli.",
    manca: () => null,
    crea: (_, campo = "tipo") => ({ formato: 1, regole: [
      regola(`Senza «${nomeLente(campo)}»`, [{ campo, op: "manca" }], "#d03238"),
      regola(`Con «${nomeLente(campo)}»`, [{ campo, op: "esiste" }], "#008a17", { opacita: 0.35 }),
    ], altri: { ...TRATTAMENTI.trasparenti.altri } }),
  },
  {
    id: "pronta:disciplina", titolo: "Per disciplina", descrizione: "Un colore per ogni disciplina dei modelli aperti.",
    manca: () => null,
    crea: (s) => ({ formato: 1, regole: proponiRegole(s, "disciplina").regole, altri: { ...TRATTAMENTI.proprio.altri } }),
  },
  {
    id: "pronta:piano", titolo: "Per piano", descrizione: "Un colore per ogni piano, dal più basso.",
    manca: (s) => ([...s.modelli.values()].some((m) => m.piani.length) ? null : "Nei modelli aperti non ci sono piani."),
    crea: (s) => {
      const piani = new Map<string, number>();
      for (const m of s.modelli.values()) for (const p of m.piani) if (!piani.has(p.nome)) piani.set(p.nome, p.quota ?? 0);
      const nomi = [...piani].sort((a, b) => a[1] - b[1]).map(([nome]) => nome).slice(0, MASSIMO_REGOLE);
      return { formato: 1, regole: nomi.map((nome, k) => regola(nome, [{ campo: "piano", op: "=", valore: nome }], tinta(k))), altri: { ...TRATTAMENTI.grigio.altri } };
    },
  },
  {
    id: "pronta:ids", titolo: "Esito dell'ultima verifica IDS", descrizione: "In rosso chi non supera l'ultima verifica IDS salvata.",
    manca: () => null,
    // dei superati la verifica salvata conserva solo il numero: qui si colora ciò che si sa
    crea: () => ({ formato: 1, regole: [
      regola("Non superato", [{ campo: "verifica.ids", op: "=", valore: NON_SUPERATO }], "#d03238"),
      regola("Superato", [{ campo: "verifica.ids", op: "=", valore: "superato" }], "#008a17"),
    ], altri: { ...TRATTAMENTI.trasparenti.altri } }),
  },
  {
    id: "pronta:interferenze", titolo: "Interferenze", descrizione: "Gli elementi dell'ultima ricerca di interferenze, per stato.",
    manca: () => null,
    crea: () => ({ formato: 1, regole: ([["Nuova", "nuovo", "#d03238"], ["Accettata", "accettato", "#f2a600"], ["Risolta", "risolto", "#008a17"], ["Ignorata", "ignorato", "#8a8f98"]] as const)
      .map(([nome, valore, colore]) => regola(nome, [{ campo: "verifica.interferenze", op: "=", valore }], colore)), altri: { ...TRATTAMENTI.trasparenti.altri } }),
  },
  {
    id: "pronta:fase", titolo: "Per fase di intervento", descrizione: "Esistente, demolito, nuovo: dalla proprietà Status dei gruppi Pset_…Common.",
    manca: (s) => ([...s.modelli.values()].some((m) => m.elementi.some((e) => {
      for (const p in e.pset ?? {}) if (e.pset![p] && Object.hasOwn(e.pset![p], "Status")) return true;
      return false;
    })) ? null : "Nei modelli aperti nessun elemento ha la proprietà Status."),
    crea: () => ({ formato: 1, regole: [
      fase("Esistente", ["EXISTING", "esistente"], "#8a8f98"), fase("Demolito", ["DEMOLISH", "DEMOLISHED", "demolito", "da demolire"], "#f2a600"),
      fase("Nuovo", ["NEW", "nuovo"], "#d03238"), fase("Temporaneo", ["TEMPORARY", "temporaneo"], "#257de0"),
    ], altri: { ...TRATTAMENTI.trasparenti.altri } }),
  },
];
export const ePronta = (id: string | null | undefined): boolean => !!id?.startsWith("pronta:");
/** La lente pronta con questo id («pronta:mancanti:<campo>» porta con sé la proprietà); null se non c'è. */
export function lentePronta(scena: Scena, id: string): LenteAttiva | null {
  const p = PRONTE.find((x) => id === x.id || (x.chiede && id.startsWith(`${x.id}:`)));
  if (!p) return null;
  const campo = id.slice(p.id.length + 1);
  const dati = p.crea(scena, campo || undefined);
  return { id, titolo: campo ? `${p.titolo}: ${nomeLente(campo)}` : p.titolo, dati };
}
/** Una lente dal suo id (salvata o pronta), già controllata e con gli esiti che le servono. */
export async function leggiLente(scena: Scena, id: string): Promise<LenteAttiva> {
  let lente: LenteAttiva | null;
  if (ePronta(id)) lente = lentePronta(scena, id);
  else {
    const l = await api.lente(id);
    lente = { id: l.id, titolo: l.titolo, dati: controllaDati(l.dati) };
  }
  if (!lente) throw new FiltroNonValido("Questa lente non c'è più.");
  await preparaLente(scena, lente);
  return lente;
}

// ---- file ----------------------------------------------------------------------------------------------------
export function scriviFile(l: { titolo: string; descrizione?: string | null; dati: DatiLente }): string {
  return `${JSON.stringify({ aura: "lente", titolo: l.titolo, descrizione: l.descrizione ?? null, dati: l.dati }, null, 2)}\n`;
}
export function leggiFile(testo: string, nome = ""): { titolo: string; descrizione: string | null; dati: DatiLente } {
  let j: Record<string, unknown>;
  try {
    j = JSON.parse(testo) as Record<string, unknown>;
  } catch {
    throw new Error("Il file non è JSON.");
  }
  const dati = controllaDati(j && typeof j === "object" && "dati" in j ? j.dati : j);
  if (!dati.regole.length) throw new Error("Nel file non c'è nessuna regola.");
  return {
    titolo: String(j.titolo ?? "").trim().slice(0, 255) || nome.replace(/\.json$/i, "") || "Lente importata",
    descrizione: j.descrizione ? String(j.descrizione).slice(0, 2000) : null, dati,
  };
}
