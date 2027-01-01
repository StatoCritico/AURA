import { avanza, dataIt, dataValida, giorniFra, type Passo, piuGiorni } from "../dati/simulazione";
import { pulsante, scelta } from "../ui/comuni";
import { h, sostituisci } from "../ui/dom";

const VELOCITA = [{ valore: "1", testo: "Lenta" }, { valore: "2", testo: "Normale" }, { valore: "5", testo: "Veloce" }];
const PASSI: { valore: Passo; testo: string }[] = [{ valore: "giorno", testo: "Un giorno" }, { valore: "settimana", testo: "Una settimana" }, { valore: "mese", testo: "Un mese" }];

/** Cursore delle date e riproduzione, sopra il modello. [su] disegna il giorno e finisce quando il modello è a posto. */
export class BarraTempo {
  readonly elemento: HTMLElement;
  giorno = "";
  #dal = "";
  #al = "";
  #passo: Passo = "settimana";
  #velocita = 2;
  /** cresce a ogni avvio e a ogni fermata: la riproduzione di prima se ne accorge e smette */
  #corsa = 0;
  #inCorsa = false;
  #cursore = h("input", { type: "range", min: "0", max: "1", step: "1", value: "0", "aria-label": "Data della simulazione", oninput: () => this.vai(piuGiorni(this.#dal, Number(this.#cursore.value))) });
  #campo = h("input", { type: "date", "aria-label": "Data", onchange: () => (dataValida(this.#campo.value) ? this.vai(this.#campo.value) : this.#scrivi()) });
  #importi = h("div", { class: "sim-importi" });
  #avvia: HTMLButtonElement;

  constructor(private readonly su: (giorno: string) => Promise<void>, esci: () => void) {
    this.#avvia = pulsante({ icona: "riproduci", titolo: "Riproduci", su: () => (this.#inCorsa ? this.ferma() : void this.#riproduci()) });
    this.elemento = h("div", { class: "sim-barra", hidden: true, role: "group", "aria-label": "Simulazione dei lavori" },
      h("div", { class: "sim-riga" }, this.#avvia,
        pulsante({ icona: "freccia", titolo: "Passo indietro", classe: "sim-indietro", su: () => this.vai(avanza(this.giorno, this.#passo, -1)) }), this.#cursore,
        pulsante({ icona: "freccia", titolo: "Passo avanti", su: () => this.vai(avanza(this.giorno, this.#passo)) }), this.#campo,
        pulsante({ testo: "Esci", titolo: "Esci dalla simulazione e torna ai colori di prima", tipo: "testo", su: esci })),
      h("div", { class: "sim-riga" }, h("label", null, h("span", { class: "nota" }, "Passo "), scelta(PASSI, this.#passo, (v) => (this.#passo = v), "Passo")),
        h("label", { class: "sim-velocita" }, h("span", { class: "nota" }, "Velocità "), scelta(VELOCITA, "2", (v) => (this.#velocita = Number(v)), "Velocità")), this.#importi));
  }
  /** I limiti del cursore; la data resta se ci sta ancora, altrimenti oggi se i lavori sono in corso, o la vigilia. */
  periodo(dal: string, al: string, oggi: string): void {
    this.#dal = dal;
    this.#al = al;
    if (this.giorno < dal || this.giorno > al) this.giorno = oggi >= dal && oggi <= al ? oggi : dal;
    this.#cursore.max = String(giorniFra(dal, al));
    this.#campo.min = dal;
    this.#campo.max = al;
    this.#scrivi();
  }
  /** Una data scelta a mano ferma la riproduzione. */
  vai(giorno: string): void {
    this.ferma();
    void this.#porta(giorno);
  }
  #porta(giorno: string): Promise<void> {
    this.giorno = giorno < this.#dal ? this.#dal : giorno > this.#al ? this.#al : giorno;
    this.#scrivi();
    return this.su(this.giorno);
  }
  #scrivi(): void {
    this.#campo.value = this.giorno;
    this.#cursore.value = String(giorniFra(this.#dal, this.giorno));
    this.#cursore.setAttribute("aria-valuetext", dataIt(this.giorno));
  }
  importi(voci: [string, string][] | null): void {
    sostituisci(this.#importi, (voci ?? []).map(([k, v]) => h("span", null, h("span", { class: "nota" }, `${k} `), h("strong", null, v))));
  }
  async #riproduci(): Promise<void> {
    const corsa = ++this.#corsa;
    this.#segna(true);
    if (this.giorno >= this.#al) await this.#porta(this.#dal);
    while (corsa === this.#corsa && this.giorno < this.#al) {
      const da = performance.now();
      await new Promise((r) => setTimeout(r, 1000 / this.#velocita));
      if (corsa !== this.#corsa) return;
      // un modello grande può metterci di più del passo: si aspetta che abbia finito, senza accumulare ritardo
      await this.#porta(avanza(this.giorno, this.#passo));
      if (performance.now() - da < 16) await new Promise((r) => requestAnimationFrame(r));
    }
    if (corsa === this.#corsa) this.ferma();
  }
  ferma(): void {
    this.#corsa++;
    if (this.#inCorsa) this.#segna(false);
  }
  #segna(corsa: boolean): void {
    this.#inCorsa = corsa;
    const b = pulsante({ icona: corsa ? "pausa" : "riproduci", titolo: corsa ? "Ferma" : "Riproduci", su: () => undefined });
    this.#avvia.replaceChildren(...b.childNodes);
    this.#avvia.title = b.title;
    this.#avvia.setAttribute("aria-label", b.title);
  }
}
