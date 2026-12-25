import type { ElementoIndice } from "../tipi";
import { nomeClasse, nomeIfc } from "./classi_it";
import type { Modello } from "./modello";

export interface CampoRicerca {
  campo: string;
  testo: string;
  gruppo: string;
}
export const CAMPI_SEMPLICI: CampoRicerca[] = [
  { campo: "classe", testo: "Classe", gruppo: "Elemento" },
  { campo: "tipo", testo: "Tipo", gruppo: "Elemento" },
  { campo: "nome", testo: "Nome", gruppo: "Elemento" },
  { campo: "codice", testo: "Codice", gruppo: "Elemento" },
  { campo: "piano", testo: "Piano", gruppo: "Elemento" },
  { campo: "materiale", testo: "Materiale", gruppo: "Elemento" },
];

/** I campi presenti davvero nei modelli aperti: proprietà e quantità trovate negli elementi. */
export function campiDi(modelli: Iterable<Modello>): CampoRicerca[] {
  const pset = new Map<string, Set<string>>();
  const quantita = new Set<string>();
  for (const m of modelli) {
    for (const e of m.elementi) {
      for (const [p, valori] of Object.entries(e.pset ?? {})) {
        let s = pset.get(p);
        if (!s) pset.set(p, (s = new Set()));
        for (const k in valori) s.add(k);
      }
      for (const k in e.quantita ?? {}) quantita.add(k);
    }
  }
  const it = (a: string, b: string) => a.localeCompare(b, "it", { numeric: true });
  return [
    ...CAMPI_SEMPLICI,
    ...[...quantita].sort(it).map((q) => ({ campo: `quantita.${q}`, testo: q, gruppo: "Quantità" })),
    ...[...pset].sort((a, b) => it(a[0], b[0])).flatMap(([p, s]) =>
      [...s].sort(it).map((k) => ({ campo: `pset.${p}.${k}`, testo: k, gruppo: p }))),
  ];
}
export function nomeCampo(campo: string): string {
  const s = CAMPI_SEMPLICI.find((c) => c.campo === campo);
  if (s) return s.testo;
  if (campo === "modello") return "Modello";
  if (campo.startsWith("quantita.")) return campo.slice(9);
  if (campo.startsWith("pset.")) return campo.slice(5).split(".").slice(1).join(".") || campo.slice(5);
  return campo;
}

/** Il nome del gruppo di proprietà può contenere punti: si cerca quello che combacia davvero. */
function daPset(e: ElementoIndice, resto: string): unknown {
  for (const [p, valori] of Object.entries(e.pset ?? {})) {
    if (resto.startsWith(`${p}.`) && resto.slice(p.length + 1) in valori) return valori[resto.slice(p.length + 1)];
  }
  return undefined;
}
export function valoriCampo(m: Modello, i: number, campo: string): unknown[] {
  const e = m.elementi[i];
  let v: unknown;
  if (campo === "classe") v = nomeIfc(e.classe);
  else if (campo === "piano") v = m.pianoDi(i);
  else if (campo === "materiale") v = e.materiali ?? [];
  else if (campo === "modello") v = m.titolo;
  else if (campo.startsWith("pset.")) v = daPset(e, campo.slice(5));
  else if (campo.startsWith("quantita.")) v = e.quantita?.[campo.slice(9)];
  else v = (e as unknown as Record<string, unknown>)[campo];
  return (Array.isArray(v) ? v : [v]).filter((x) => x !== null && x !== undefined && x !== "");
}
/** Valori diversi del campo, per suggerirli mentre si scrive un filtro. */
export function suggerimenti(modelli: Iterable<Modello>, campo: string, massimo = 200): { valore: string; testo: string }[] {
  const s = new Map<string, number>();
  for (const m of modelli) {
    for (let i = 0; i < m.elementi.length; i++) {
      for (const v of valoriCampo(m, i, campo)) {
        if (typeof v === "object") continue;
        const t = typeof v === "boolean" ? (v ? "vero" : "falso") : String(v);
        s.set(t, (s.get(t) ?? 0) + 1);
        if (s.size > 5000) break;
      }
    }
  }
  return [...s].sort((a, b) => b[1] - a[1]).slice(0, massimo)
    .map(([valore]) => ({ valore, testo: campo === "classe" ? `${nomeClasse(valore)} · ${valore}` : valore }));
}
