import * as OBC from "@thatopen/components";
import type { Motore } from "./motore";

export interface SpecificaIds {
  indice: number;
  nome: string;
  descrizione: string;
  requisiti: string;
  versioniIfc: string[];
  obbligatoria: boolean;
}
export interface EsitoSpecifica {
  superata: boolean;
  applicabili: number;
  elementi: { versione: string; id: number; superato: boolean; motivi: string[] }[];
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

/** Il primo controllo non superato di ogni requisito, in parole. */
function motivo(f: OBC.IDSItemFacetCheck): string {
  const c = f.checks.find((x) => !x.pass) ?? f.checks[0];
  const chi = FACCETTE[f.facetType] ?? f.facetType;
  if (!c) return f.cardinality === "prohibited" ? `${chi}: presente ma vietata` : `${chi}: assente`;
  const nome = c.parameter ? PARAMETRI[c.parameter] ?? c.parameter : "";
  const vuole = richiesto(c.requiredValue);
  const ha = testo(c.currentValue);
  const primo = f.checks.find((x) => x.parameter === "BaseName" || x.parameter === "Name");
  const di = primo && primo !== c ? richiesto(primo.requiredValue) : "";
  if (f.facetType === "Property" && f.cardinality !== "prohibited" && !ha && (c.parameter === "BaseName" || c.parameter === "PropertySet")) {
    return c.parameter === "BaseName" ? `Manca la proprietà ${vuole}` : `Manca il gruppo di proprietà ${vuole}`;
  }
  const testa = `${chi}${di ? ` «${di}»` : ""}${nome ? `, ${nome}` : ""}`;
  if (f.cardinality === "prohibited") return `${testa}: presente ma vietata`;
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
    if (!this.#specifiche.length) throw new Error("Nel file IDS non c'è nessuna specifica leggibile.");
    return this.#specifiche.map((s, indice) => ({
      indice,
      nome: testo(s.name) || `Specifica ${indice + 1}`,
      descrizione: testo(s.description) || testo(s.instructions),
      requisiti: testo(s.requirementsDescription),
      versioniIfc: [...s.ifcVersion],
      obbligatoria: s.applicabilityMinOccurs > 0,
    }));
  }

  async esegui(indice: number, versioni: string[]): Promise<EsitoSpecifica> {
    const s = this.#specifiche[indice];
    const modelli = versioni.map((v) => new RegExp(`^${v.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}$`));
    const { pass, applicable, result } = await s.verify(modelli, { skipIfFails: false });
    const elementi: EsitoSpecifica["elementi"] = [];
    for (const [versione, mappa] of result) {
      for (const [id, r] of mappa) {
        elementi.push({ versione, id, superato: r.pass, motivi: r.pass ? [] : r.checks.filter((c) => !c.pass).map(motivo) });
      }
    }
    return { superata: pass, applicabili: applicable, elementi };
  }
}
