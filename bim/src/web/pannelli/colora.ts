import { coloraPer } from "../dati/colori";
import type { VoceLegenda } from "../dati/scena";
import { campiDi } from "../dati/valori";
import { h, numero, sostituisci } from "../ui/dom";
import { campo, pulsante } from "../ui/comuni";
import type { Contesto, Pannello } from "./contesto";

export function legenda(c: Contesto, voci: VoceLegenda[]): HTMLElement {
  return h("ul", { class: "legenda" }, voci.map((v) => h("li", null,
    h("button", { type: "button", title: `Scegli «${v.etichetta}»`, onclick: () => c.scena.seleziona(new Map(v.elementi)) },
      h("span", { class: "tinta", style: `background:${v.colore}` }), h("span", { class: "legenda-nome" }, v.etichetta),
      h("span", { class: "conta" }, numero(v.quanti))),
    pulsante({ icona: "isola", titolo: `Isola «${v.etichetta}»`,
      su: () => { c.scena.isola(v.elementi); void c.inquadra(v.elementi); } }))));
}

/** Colora gli elementi secondo una proprietà, con la legenda. */
export class PannelloColora implements Pannello {
  readonly id = "colora";
  readonly titolo = "Colora per proprietà";
  readonly elemento: HTMLElement;
  #scelta = h("select", { onchange: () => this.#colora() });
  #legenda = h("div", { class: "pila" });
  #vecchi = "";

  constructor(private readonly c: Contesto) {
    this.elemento = h("div", { class: "pannello-corpo" }, campo("Proprietà", this.#scelta), this.#legenda);
    c.scena.su("colori", () => this.#disegna());
  }
  mostra(): void {
    const id = [...this.c.scena.modelli.keys()].join();
    if (id !== this.#vecchi) {
      this.#vecchi = id;
      const gruppi = new Map<string, HTMLElement>();
      const voci = [{ campo: "modello", testo: "Modello", gruppo: "Elemento" }, ...campiDi(this.c.scena.modelli.values())];
      for (const v of voci) {
        if (v.campo === "nome" || v.campo === "codice") continue;
        let g = gruppi.get(v.gruppo);
        if (!g) gruppi.set(v.gruppo, (g = h("optgroup", { label: v.gruppo })));
        g.append(h("option", { value: v.campo }, v.testo));
      }
      sostituisci(this.#scelta, h("option", { value: "" }, "Nessun colore (aspetto del modello)"), [...gruppi.values()]);
    }
    this.#disegna();
  }
  #colora(): void {
    const v = this.#scelta.value;
    this.c.scena.colora(v ? coloraPer(this.c.scena.modelli.values(), v) : null);
  }
  #disegna(): void {
    const k = this.c.scena.colorazione;
    this.#scelta.value = k?.origine.startsWith("campo:") ? k.origine.slice(6) : "";
    sostituisci(this.#legenda,
      k && !k.origine.startsWith("campo:") && h("p", { class: "nota" }, `Ora i colori vengono da: ${k.titolo}.`),
      k ? legenda(this.c, k.voci) : h("p", { class: "vuoto" }, "Scegli una proprietà: ogni valore avrà il suo colore."),
      k && h("div", { class: "azioni" },
        k.origine.startsWith("campo:") && pulsante({ testo: "Trasforma in lente", icona: "lente", tipo: "tonale",
          titolo: "Una regola per ogni valore, da cambiare, salvare e condividere", su: () => this.c.nuovaLente(k.origine.slice(6)) }),
        pulsante({ testo: "Togli i colori", tipo: "contorno", su: () => this.c.scena.colora(null) })));
  }
}
