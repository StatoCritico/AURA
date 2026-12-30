import type { Asse } from "../adattatore/sezioni";
import { vuoto } from "../dati/modello";
import { h, metri, ritarda, sostituisci } from "../ui/dom";
import { avviso, interruttore, pulsante } from "../ui/comuni";
import type { Contesto, Pannello } from "./contesto";

/** Piani di taglio: aggiungi, sposta con il cursore o con la maniglia, inverti, scatola sulla selezione. */
export class PannelloSezioni implements Pannello {
  readonly id = "sezioni";
  readonly titolo = "Sezioni";
  readonly elemento: HTMLElement;
  #elenco = h("div");
  #giro = 0;
  /** true mentre si aspetta il tocco sulla faccia */
  aspettaFaccia = false;
  #faccia: HTMLButtonElement;

  constructor(private readonly c: Contesto) {
    const nuovo = (asse: Asse, testo: string, titolo: string, guida?: string) =>
      pulsante({ testo, titolo, tipo: "contorno", guida, su: () => void c.sezioni.suAsse(asse) });
    this.#faccia = pulsante({ testo: "Su una faccia", tipo: "contorno", premuto: false,
      titolo: "Tocca una faccia del modello: il taglio sarà parallelo a quella faccia", su: () => this.prendiFaccia(!this.aspettaFaccia) });
    this.elemento = h("div", { class: "pannello-corpo" },
      h("div", { class: "azioni", role: "group", "aria-label": "Nuova sezione" },
        nuovo("z", "Orizzontale", "Taglio orizzontale", "sezioni-orizzontale"), nuovo("x", "Verticale X", "Taglio perpendicolare all'asse X"),
        nuovo("y", "Verticale Y", "Taglio perpendicolare all'asse Y"), this.#faccia,
        pulsante({ testo: "Scatola", icona: "scatola", tipo: "contorno", titolo: "Sei piani intorno agli elementi scelti (o a tutto)",
          su: () => void this.#scatola() })),
      this.#elenco);
    c.sezioni.suCambio = ritarda(() => void this.aggiorna(), 30);
    void this.aggiorna();
  }
  prendiFaccia(si: boolean): void {
    this.aspettaFaccia = si;
    this.#faccia.setAttribute("aria-pressed", String(si));
    document.body.classList.toggle("mira", si);
    if (si) avviso("Tocca una faccia del modello.");
  }
  async #scatola(): Promise<void> {
    const { scena, motore, sezioni } = this.c;
    const ids = new Map([...scena.espandi(scena.selezione)].map(([id, s]) => [id, scena.modelli.get(id)!.idDi(s)]));
    const b = await motore.riquadro(vuoto(scena.selezione) ? undefined : ids);
    if (b.isEmpty()) return;
    sezioni.scatola(b);
    void this.c.inquadra(vuoto(scena.selezione) ? null : scena.selezione);
  }
  async aggiorna(): Promise<void> {
    const giro = ++this.#giro;
    const { sezioni } = this.c;
    const righe = await Promise.all(sezioni.elenco.map(async (s) => ({ s, corsa: await sezioni.corsa(s.id) })));
    if (giro !== this.#giro) return;
    // il cursore che si sta trascinando non si ricostruisce
    if (this.#elenco.contains(document.activeElement) && document.activeElement?.matches("input[type=range]:active")) return;
    if (!righe.length) {
      sostituisci(this.#elenco, h("p", { class: "vuoto" }, "Nessuna sezione. Aggiungine una: poi si sposta con il cursore o con la freccia nel disegno."));
      return;
    }
    sostituisci(this.#elenco,
      interruttore("Mostra i piani nel disegno", sezioni.maniglieVisibili, (v) => sezioni.mostraManiglie(v)),
      righe.map(({ s, corsa }) => {
        const quota = h("output", { class: "conta" }, corsa ? metri(corsa.valore) : "");
        return h("section", { class: "scheda" },
          h("div", { class: "scheda-testa" }, interruttore(s.nome, sezioni.attiva(s.id), (v) => sezioni.accendi(s.id, v)),
            pulsante({ icona: "inverti", titolo: "Inverti il lato tolto", su: () => sezioni.inverti(s.id) }),
            pulsante({ icona: "cestino", titolo: "Togli la sezione", su: () => sezioni.togli(s.id) })),
          corsa && h("div", { class: "cursore", "data-guida": "sezioni-cursore" }, h("input", {
            type: "range", min: corsa.min, max: corsa.max, step: "0.01", value: corsa.valore, "aria-label": `Posizione di ${s.nome}`,
            oninput: (e: Event) => {
              const v = Number((e.target as HTMLInputElement).value);
              quota.textContent = metri(v);
              sezioni.sposta(s.id, v, false);
            },
            onchange: (e: Event) => sezioni.sposta(s.id, Number((e.target as HTMLInputElement).value)),
          }), quota));
      }),
      h("div", { class: "azioni" }, pulsante({ testo: "Togli tutte", tipo: "testo", guida: "sezioni-togli", su: () => sezioni.togliTutte() })));
  }
  nascondi(): void {
    if (this.aspettaFaccia) this.prendiFaccia(false);
  }
}
