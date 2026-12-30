import type { VistaSalvata } from "../tipi";
import { api } from "../api";
import { h, messaggioErrore, sostituisci } from "../ui/dom";
import { avviso, chiediTitolo, conferma, pulsante } from "../ui/comuni";
import type { VistaNota } from "../adattatore/motore";
import type { Contesto, Pannello } from "./contesto";

const NOTE: { v: VistaNota; testo: string }[] = [
  { v: "assonometria", testo: "Assonometria" }, { v: "alto", testo: "Dall'alto" }, { v: "fronte", testo: "Fronte" },
  { v: "retro", testo: "Retro" }, { v: "sinistra", testo: "Sinistra" }, { v: "destra", testo: "Destra" },
];

/** Viste standard e viste salvate (camera, classi, sezioni, colori, selezione). */
export class PannelloViste implements Pannello {
  readonly id = "viste";
  readonly titolo = "Viste";
  readonly elemento: HTMLElement;
  #elenco = h("div", { "aria-live": "polite" });
  #azioni = h("div", { class: "azioni" });
  #viste: VistaSalvata[] | null = null;

  constructor(private readonly c: Contesto) {
    this.elemento = h("div", { class: "pannello-corpo" },
      h("div", { class: "azioni", role: "group", "aria-label": "Viste standard", "data-guida": "viste-standard" }, NOTE.map((n) =>
        pulsante({ testo: n.testo, tipo: "contorno", su: () => void c.motore.vista(n.v) }))),
      h("h3", null, "Viste salvate"), this.#azioni, this.#elenco);
  }
  mostra(): void {
    sostituisci(this.#azioni, this.c.puoScrivere() && pulsante({ testo: "Salva la vista di adesso", icona: "salva", tipo: "tonale",
      su: () => chiediTitolo("Salva la vista", "", (t, condivisa) => void this.#salva(t, condivisa)) }));
    void this.#carica();
  }
  async #carica(): Promise<void> {
    if (!this.#viste) sostituisci(this.#elenco, h("p", { class: "nota" }, "Leggo le viste salvate…"));
    try {
      this.#viste = await api.viste(this.c.sede);
      this.#disegna();
    } catch (e) {
      sostituisci(this.#elenco, h("p", { class: "errore-riga", role: "alert" }, `Viste non lette: ${messaggioErrore(e)}`));
    }
  }
  #disegna(): void {
    sostituisci(this.#elenco, !this.#viste?.length ? h("p", { class: "vuoto" }, "Nessuna vista salvata.")
      : h("ul", { class: "elenco" }, this.#viste.map((v) => h("li", null,
        h("button", { type: "button", class: "voce", onclick: () => void this.c.ripristinaVista(v.dati) }, v.titolo,
          v.condivisa && h("span", { class: "etichetta" }, "condivisa")),
        this.c.puoScrivere() && pulsante({ icona: "cestino", titolo: `Elimina la vista ${v.titolo}`,
          su: () => conferma("Elimina la vista", `Elimino «${v.titolo}»?`, "Elimina", () => void this.#togli(v)) })))));
  }
  async #salva(titolo: string, condivisa: boolean): Promise<void> {
    try {
      await api.salvaVista({ titolo, condivisa, dati: this.c.statoVista(), sede_id: this.c.sede });
      avviso("Vista salvata.");
      await this.#carica();
    } catch (e) {
      avviso(`Vista non salvata: ${messaggioErrore(e)}`, "errore");
    }
  }
  async #togli(v: VistaSalvata): Promise<void> {
    try {
      await api.togliVista(v.id);
      await this.#carica();
    } catch (e) {
      avviso(`Vista non eliminata: ${messaggioErrore(e)}`, "errore");
    }
  }
}
