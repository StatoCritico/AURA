import type { SfondoContesto } from "../tipi";
import { avviso, campo, conferma, interruttore, pulsante, scelta } from "../ui/comuni";
import { h, messaggioErrore, plurale, sostituisci } from "../ui/dom";
import type { Contesto, Pannello } from "./contesto";

const ORIGINI = {
  salvata: "Posizione corretta a mano e salvata.",
  crs: "Posizione dalla georeferenziazione del modello.",
  coordinate: "Posizione dalle coordinate UTM del modello.",
  sito: "Posizione dalle coordinate scritte nel sito del modello.",
  sede: "Il modello non ha coordinate utilizzabili: il suo centro sta sul punto della sede in Patrimonio.",
};

/** «Contesto»: i dintorni 3D della sede, con gli stessi dati della mappa di Patrimonio. */
export class PannelloDintorni implements Pannello {
  readonly id = "dintorni";
  readonly titolo = "Contesto";
  readonly elemento = h("div", { class: "pannello-corpo" });
  #modificata = false;

  constructor(private readonly c: Contesto) {
    this.disegna();
  }
  mostra(): void {
    this.disegna();
  }
  disegna(): void {
    const d = this.c.dintorni;
    if (d.stato !== "pronto") this.#modificata = false;
    sostituisci(this.elemento,
      interruttore("Mostra i dintorni della sede", d.acceso, (si) => (si ? void d.accendi() : d.spegni())),
      d.stato === "spento" && h("p", { class: "nota" }, "Edifici e terreno attorno alla sede, come nella vista «Modello» della mappa di Patrimonio."),
      d.stato === "carica" && h("p", { class: "nota", role: "status" }, "Carico i dintorni…"),
      d.stato === "errore" && h("p", { class: "errore-riga", role: "alert" }, d.errore),
      d.stato === "pronto" && this.#pronto());
  }
  #pronto(): Node[] {
    const d = this.c.dintorni;
    return [
      h("p", { class: "nota" }, `${plurale(d.quanti, "edificio", "edifici")} attorno al modello.`),
      ...d.avvisi.map((a) => h("p", { class: "nota" }, a)),
      campo("Terreno", scelta<SfondoContesto>([{ valore: "ortofoto", testo: "Ortofoto" }, { valore: "mappa", testo: "Mappa" }, { valore: "nessuno", testo: "Nessuno" }],
        d.sfondo, (v) => d.cambiaSfondo(v), "Terreno")),
      interruttore("Finestre ipotetiche sugli edifici", d.finestre, (v) => d.cambiaFinestre(v)),
      interruttore(`Mostra anche gli edifici al posto del modello (${d.nascosti})`, d.sovrapposti, (v) => d.cambiaSovrapposti(v)),
      h("div", { class: "azioni" }, pulsante({ icona: "inquadra", testo: "Inquadra i dintorni", tipo: "tonale", su: () => void d.inquadra() })),
      h("h3", null, "Posizione del modello"),
      h("p", { class: "nota" }, ORIGINI[d.sede!.posizione!.origine]),
      ...(this.c.puoScrivere() ? this.#posizione() : []),
    ];
  }
  #posizione(): Node[] {
    const d = this.c.dintorni;
    const p = d.posizione!, [est, nord] = d.scostamento();
    const casella = (v: number, passo: string) => h("input", { type: "number", step: passo, value: String(Math.round(v * 100) / 100), oninput: () => muovi() });
    const r = casella(p.rotazione, "1"), e = casella(est, "0.5"), n = casella(nord, "0.5"), q = casella(p.terra, "0.1");
    const salva = pulsante({ testo: "Salva per tutti", icona: "salva", tipo: "pieno", su: () => void this.#fai(() => d.salva(), "Posizione salvata.") });
    const annulla = pulsante({ testo: "Annulla", tipo: "testo", su: () => { this.#modificata = false; d.annullaSpostamento(); } });
    const stato = () => {
      salva.disabled = !this.#modificata || !d.sede!.salvabile;
      annulla.disabled = !this.#modificata;
    };
    const muovi = () => {
      const v = [e, n, r, q].map((x) => x.valueAsNumber);
      if (!v.every(Number.isFinite)) return; // casella ancora a metà
      d.sposta(v[0], v[1], ((((v[2] + 180) % 360) + 360) % 360) - 180, v[3]);
      this.#modificata = true;
      stato();
    };
    stato();
    return [
      h("div", { class: "griglia-due" },
        campo("Rotazione dal nord (°)", r), campo("Quota del terreno (m)", q),
        campo("Est dalla sede (m)", e), campo("Nord dalla sede (m)", n)),
      h("p", { class: "nota" }, "La quota del terreno è quella del modello che sta a terra. Il terreno è piatto."),
      !d.sede!.salvabile ? h("p", { class: "nota" }, "Per salvare la posizione manca l'aggiornamento del database (migrazione 0223).") : h("span", null),
      h("div", { class: "azioni" }, salva, annulla,
        d.sede!.posizione!.origine === "salvata" && pulsante({ testo: "Torna alla posizione automatica", tipo: "testo",
          su: () => conferma("Posizione automatica", "Tolgo la posizione salvata, per tutti gli utenti?", "Togli", () => void this.#fai(() => d.togliSalvata(), "Posizione automatica.")) })),
    ];
  }
  async #fai(f: () => Promise<void>, fatto: string): Promise<void> {
    try {
      await f();
      avviso(fatto);
    } catch (x) {
      avviso(`Posizione non salvata: ${messaggioErrore(x)}`, "errore");
    }
  }
}
