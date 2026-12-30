import * as OBC from "@thatopen/components";
import type { Motore } from "./motore";

export interface SpecificaIds {
  indice: number;
  nome: string;
  descrizione: string;
  requisiti: string;
  versioniIfc: string[];
  obbligatoria: boolean;
  /** nel modello non ce ne deve essere nessuno */
  vietata: boolean;
  /** ciò che la libreria non controlla o controlla male: la specifica si esegue solo sul server */
  limiti: string[];
  /** proprietà richieste senza un valore: la libreria accetta anche quelle scritte ma vuote */
  presenza: { gruppi: string[]; nomi: string[] }[];
}
export interface EsitoSpecifica {
  superata: boolean;
  applicabili: number;
  elementi: { versione: string; id: number; guid: string; superato: boolean; motivi: string[] }[];
}

type Grezzo = Record<string, unknown>;
const elenco = (v: unknown): Grezzo[] => (v == null ? [] : (Array.isArray(v) ? v : [v]) as Grezzo[]);
/** Misure senza unità: per queste non serve nessuna conversione. */
const SENZA_UNITA = /^IFC(RATIO|NORMALISEDRATIO|POSITIVERATIO|COUNT|NUMERIC|DESCRIPTIVE|MONETARY|PARAMETERVALUE|CONTEXTDEPENDENT|PH)/;

/** Attributi che la conversione toglie o riscrive, o che la libreria tiene altrove. */
const NON_LETTI = /^(GlobalId|Representation|ObjectPlacement|CompositionType|OwnerHistory|Elevation|RefElevation|RefLatitude|RefLongitude)$/;

/** I nomi scritti uno per uno; null se è un modello o altro. */
function nominati(v: unknown): string[] | null {
  const x = (v ?? {}) as Grezzo;
  if ("simpleValue" in x) return [String(x.simpleValue)];
  const r = x.restriction as Grezzo | undefined;
  return r?.enumeration ? elenco(r.enumeration).map((e) => String(e.value)) : null;
}
function limitiValore(v: unknown, testo: boolean): string[] {
  const x = (v ?? {}) as Grezzo;
  if (testo && typeof x.simpleValue === "number") return ["codici fatti di sole cifre"];
  const r = x.restriction as Grezzo | undefined;
  if (!r) return [];
  const fuori: string[] = [];
  const generi = [["enumeration"], ["pattern"], ["minInclusive", "minExclusive", "maxInclusive", "maxExclusive"], ["length", "minLength", "maxLength"]]
    .filter((g) => g.some((k) => k in r)).length;
  if (generi > 1 || (Array.isArray(r.pattern) && r.pattern.length > 1)) fuori.push("vincoli combinati");
  if (!generi || "totalDigits" in r || "fractionDigits" in r) fuori.push("un vincolo non previsto");
  // \i, \c, \p, le sottrazioni di caratteri, ^ e $: nelle espressioni di XSD valgono altro che in quelle del browser
  if (elenco(r.pattern).some((p) => /\\[icpICP]|-\[|[$]|(^|[^[\\])\^/.test(String(p.value)))) fuori.push("un'espressione regolare di XSD");
  if (elenco(r.pattern).length && !String(r.base ?? "").includes("string")) fuori.push("un'espressione regolare su un numero");
  if (String(r.base ?? "").includes("string") && elenco(r.enumeration).some((e) => typeof e.value === "number")) fuori.push("codici fatti di sole cifre");
  return fuori;
}
/** La libreria (3.6.1) dà per superati, o non trova, requisiti che non controlla: qui si riconoscono dal file. */
function limiti(spec: Grezzo): { limiti: string[]; presenza: SpecificaIds["presenza"] } {
  // un elemento senza figli né attributi arriva come testo vuoto
  const oggetto = (v: unknown) => (v && typeof v === "object" ? v : {}) as Grezzo;
  const app = oggetto(spec.applicability);
  const req = oggetto(spec.requirements);
  const fuori = new Set<string>();
  const presenza: SpecificaIds["presenza"] = [];
  const NOMI: Record<string, string> = { attribute: "gli attributi", classification: "le classificazioni", partOf: "l'appartenenza a un insieme", material: "i materiali" };
  for (const k of ["attribute", "classification", "partOf", "material"]) if (k in app) fuori.add(`${NOMI[k]} come condizione`);
  for (const k of ["classification", "partOf", "material"]) if (k in req) fuori.add(NOMI[k]);
  for (const [dove, x] of [["app", app], ["req", req]] as const) {
    for (const k of ["entity", "attribute", "property"]) {
      for (const f of elenco(x[k])) {
        if (dove === "req" && f.cardinality === "optional") fuori.add("i requisiti facoltativi");
        if (k === "attribute" && nominati(f.name)?.some((n) => NON_LETTI.test(n))) fuori.add("un attributo che la libreria non legge");
        const tipo = String(f.dataType ?? "").toUpperCase();
        const comeTesto = k !== "property" || !tipo || /LABEL|TEXT|IDENTIFIER/.test(tipo);
        for (const v of [f.name, f.predefinedType, f.propertySet, f.baseName]) for (const l of limitiValore(v, false)) fuori.add(l);
        for (const l of limitiValore(f.value, comeTesto)) fuori.add(l);
        if (k !== "property") continue;
        if (f.value !== undefined && /MEASURE$/.test(tipo) && !SENZA_UNITA.test(tipo)) fuori.add("i valori delle misure (unità del modello)");
        if (dove === "app" && f.dataType) fuori.add("il tipo di dato come condizione");
        if (dove === "req" && f.value === undefined && !tipo && (f.cardinality ?? "required") === "required") {
          const gruppi = nominati(f.propertySet);
          const nomi = nominati(f.baseName);
          if (gruppi && nomi) presenza.push({ gruppi, nomi });
          else fuori.add("la presenza di proprietà indicate con un modello");
        }
      }
    }
  }
  return { limiti: [...fuori], presenza };
}

const FACCETTE: Record<string, string> = {
  Entity: "Classe", Attribute: "Attributo", Property: "Proprietà", Classification: "Classificazione",
  Material: "Materiale", PartOf: "Parte di",
};
const PARAMETRI: Record<string, string> = {
  Name: "nome", PredefinedType: "tipo predefinito", Value: "valore", System: "sistema", URI: "URI",
  PropertySet: "gruppo di proprietà", BaseName: "proprietà", DataType: "tipo di dato", Entity: "classe",
  Relation: "relazione",
};
const testo = (v: unknown): string => (v == null ? "" : typeof v === "object" ? "" : String(v));

function richiesto(r: unknown): string {
  if (r == null) return "";
  if (typeof r !== "object") return String(r);
  const p = r as { type?: string; parameter?: unknown };
  switch (p.type) {
    case "simple":
      return String(p.parameter);
    case "enumeration":
      return `uno fra ${(p.parameter as unknown[]).join(", ")}`;
    case "pattern":
      return `il modello «${String(p.parameter)}»`;
    case "bounds": {
      const b = p.parameter as { min?: number; minInclusive?: boolean; max?: number; maxInclusive?: boolean };
      const parti: string[] = [];
      if (b.min !== undefined) parti.push(`${b.minInclusive ? "≥" : ">"} ${b.min}`);
      if (b.max !== undefined) parti.push(`${b.maxInclusive ? "≤" : "<"} ${b.max}`);
      return parti.join(" e ");
    }
    case "length": {
      const b = p.parameter as { min?: number; length?: number; max?: number };
      return b.length !== undefined ? `lunghezza ${b.length}` : `lunghezza fra ${b.min ?? 0} e ${b.max ?? "∞"}`;
    }
    default:
      return "";
  }
}

/** Il primo controllo non superato di ogni requisito, in parole (le stesse di bim/src/server/ids.js). */
function motivo(f: OBC.IDSItemFacetCheck): string {
  const c = f.checks.find((x) => !x.pass) ?? f.checks[0];
  const chi = FACCETTE[f.facetType] ?? f.facetType;
  if (f.cardinality === "prohibited") {
    const quale = f.checks.find((x) => x.parameter === "BaseName" || x.parameter === "Name");
    return `${chi}${quale ? ` «${richiesto(quale.requiredValue)}»` : ""}: non deve esserci`;
  }
  if (!c) return `${chi}: assente`;
  const nome = c.parameter ? PARAMETRI[c.parameter] ?? c.parameter : "";
  const vuole = richiesto(c.requiredValue);
  const ha = testo(c.currentValue);
  const primo = f.checks.find((x) => x.parameter === "BaseName" || x.parameter === "Name");
  const di = primo && primo !== c ? richiesto(primo.requiredValue) : "";
  if (f.facetType === "Property" && !ha && (c.parameter === "BaseName" || c.parameter === "PropertySet")) {
    return c.parameter === "BaseName" ? `Manca la proprietà ${vuole}` : `Manca il gruppo di proprietà ${vuole}`;
  }
  const testa = `${chi}${di ? ` «${di}»` : ""}${nome ? `, ${nome}` : ""}`;
  return `${testa}: ${vuole ? `richiesto ${vuole}, ` : ""}${ha ? `trovato ${ha}` : "non presente"}`;
}

export class Ids {
  #c: OBC.IDSSpecifications;
  #specifiche: OBC.IDSSpecification[] = [];
  titolo = "";

  constructor(motore: Motore) {
    this.#c = motore.componenti.get(OBC.IDSSpecifications);
    // come vuole lo standard: un elemento è interessato solo se rispetta tutte le condizioni
    this.#c.strictApplicability = true;
  }

  carica(xml: string): SpecificaIds[] {
    this.#c.list.clear();
    this.#specifiche = [];
    const documento = new DOMParser().parseFromString(xml, "application/xml");
    if (documento.querySelector("parsererror") || documento.documentElement.localName !== "ids") {
      throw new Error("Il file non è un IDS valido (manca l'elemento <ids>).");
    }
    this.#specifiche = this.#c.load(xml);
    this.titolo = testo(this.#c.IDSInfo?.title);
    const grezzo = OBC.IDSSpecifications.xmlParser.parse(xml).ids as Grezzo;
    const grezze = elenco((grezzo.specifications as Grezzo | undefined)?.specification);
    if (!grezze.length) throw new Error("Nel file IDS non c'è nessuna specifica leggibile.");
    // la libreria salta le specifiche incomplete: con numeri diversi da quelli del server gli esiti non corrisponderebbero
    if (grezze.length !== this.#specifiche.length) throw new Error("Una specifica del file non ha il nome o la versione IFC.");
    return this.#specifiche.map((s, indice) => ({
      indice,
      nome: testo(s.name) || `Specifica ${indice + 1}`,
      descrizione: testo(s.description) || testo(s.instructions),
      requisiti: testo(s.requirementsDescription),
      versioniIfc: [...s.ifcVersion],
      obbligatoria: s.applicabilityMinOccurs > 0,
      vietata: s.applicabilityMaxOccurs === 0,
      ...limiti(grezze[indice]),
    }));
  }

  async esegui(indice: number, versioni: string[]): Promise<EsitoSpecifica> {
    const s = this.#specifiche[indice];
    const modelli = versioni.map((v) => new RegExp(`^${v.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`));
    const { pass, applicable, result } = await s.verify(modelli, { skipIfFails: false });
    const elementi: EsitoSpecifica["elementi"] = [];
    for (const [versione, mappa] of result) {
      for (const [id, r] of mappa) {
        elementi.push({ versione, id, guid: r.guid ?? "", superato: r.pass, motivi: r.pass ? [] : r.checks.filter((c) => !c.pass).map(motivo) });
      }
    }
    return { superata: pass, applicabili: applicable, elementi };
  }
}
