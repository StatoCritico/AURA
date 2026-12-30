import { nomeClasse, nomeIfc } from "../dati/classi_it";
import { quanti, vuoto } from "../dati/modello";
import { h, numero, plurale, sostituisci } from "../ui/dom";
import { pulsante } from "../ui/comuni";
import { apriStoria } from "./storia";
import type { Contesto, Pannello } from "./contesto";

export function valoreLeggibile(v: unknown): string {
  if (v == null || v === "") return "–";
  if (typeof v === "boolean") return v ? "Sì" : "No";
  if (v === "TRUE" || v === ".T.") return "Sì";
  if (v === "FALSE" || v === ".F.") return "No";
  if (typeof v === "number") return numero(v, 4);
  if (Array.isArray(v)) return v.map(valoreLeggibile).join(", ");
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    if ("valore" in o) return `${valoreLeggibile(o.valore)}${o.unita ? ` ${String(o.unita)}` : ""}`;
    return JSON.stringify(v);
  }
  return String(v);
}

/** Proprietà dell'elemento scelto; con più elementi un riepilogo per classe. */
export class PannelloProprieta implements Pannello {
  readonly id = "proprieta";
  readonly titolo = "Proprietà";
  readonly elemento = h("div", { class: "pannello-corpo" });
  #chiusi = new Set<string>();

  constructor(private readonly c: Contesto, private readonly vaiAllaClasse: (modello: string, i: number) => void) {
    c.scena.su("selezione", () => this.aggiorna());
    this.aggiorna();
  }
  #gruppo(titolo: string, righe: [string, unknown][]): HTMLElement | null {
    if (!righe.length) return null;
    return h("details", {
      open: !this.#chiusi.has(titolo),
      ontoggle: (e: Event) => {
        if ((e.target as HTMLDetailsElement).open) this.#chiusi.delete(titolo);
        else this.#chiusi.add(titolo);
      },
    }, h("summary", null, titolo),
    h("table", { class: "proprieta" }, h("tbody", null,
      righe.map(([k, v]) => h("tr", null, h("th", { scope: "row" }, k), h("td", null, valoreLeggibile(v)))))));
  }
  aggiorna(): void {
    const { scena } = this.c;
    if (vuoto(scena.selezione)) {
      sostituisci(this.elemento, h("p", { class: "vuoto" }, "Tocca un elemento del modello per vederne le proprietà."));
      return;
    }
    const n = quanti(scena.selezione);
    if (n > 1) {
      const per = new Map<string, number>();
      for (const [id, s] of scena.selezione) {
        const m = scena.modelli.get(id);
        if (m) for (const i of s) per.set(m.elementi[i].classe, (per.get(m.elementi[i].classe) ?? 0) + 1);
      }
      sostituisci(this.elemento, h("h3", null, plurale(n, "elemento scelto", "elementi scelti")),
        this.#gruppo("Per classe", [...per].sort((a, b) => b[1] - a[1]).map(([k, v]) => [nomeClasse(k), v])));
      return;
    }
    for (const [id, s] of scena.selezione) {
      const m = scena.modelli.get(id);
      const i = s.values().next().value;
      if (!m || i === undefined) continue;
      const e = m.elementi[i];
      const base: [string, unknown][] = [
        ["Classe", nomeIfc(e.classe)], ["Tipo", e.tipo], ["Tipo predefinito", e.tipo_predefinito],
        ["Nome esteso", e.nome_lungo], ["Descrizione", e.descrizione], ["Codice", e.codice], ["Piano", m.pianoDi(i)],
        ["Materiali", e.materiali?.length ? e.materiali : null], ["Modello", m.titolo], ["GUID", e.guid],
      ];
      sostituisci(this.elemento,
        h("h3", null, m.nome(i)), h("p", { class: "nota" }, nomeClasse(e.classe)),
        h("div", { class: "azioni" },
          pulsante({ testo: "Nella lista delle classi", tipo: "testo", icona: "classi", su: () => this.vaiAllaClasse(id, i) }),
          e.guid && pulsante({ testo: "Storia", titolo: "In quali versioni c'è e che cosa è cambiato", tipo: "testo", icona: "storia",
            su: () => apriStoria(id, e.guid, m.nome(i)) })),
        this.#gruppo("Identità", base.filter(([, v]) => v != null && v !== "")),
        this.#gruppo("Classificazioni", (e.classificazioni ?? []).map((c) =>
          [c.sistema || "Classificazione", [c.codice, c.nome].filter(Boolean).join(" – ")])),
        this.#gruppo("Dalla geometria", ([
          ["Area della superficie", e.geometria?.area == null ? null : `${numero(e.geometria.area, 2)} m²`],
          ["Volume dei solidi", e.geometria?.volume == null ? null : `${numero(e.geometria.volume, 3)} m³`],
        ] as [string, unknown][]).filter(([, v]) => v != null)),
        this.#gruppo("Quantità", Object.entries(e.quantita ?? {})),
        Object.entries(e.pset ?? {}).map(([nome, p]) => this.#gruppo(nome, Object.entries(p))),
        !Object.keys(e.pset ?? {}).length && h("p", { class: "nota" }, "Il modello non ha gruppi di proprietà per questo elemento."));
    }
  }
}
