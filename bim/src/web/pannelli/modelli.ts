import { nomeDisciplina } from "../dati/classi_it";
import { h, plurale, sostituisci } from "../ui/dom";
import { interruttore, pulsante } from "../ui/comuni";
import type { Contesto, Pannello } from "./contesto";

/** Modelli aperti: acceso/spento, avanzamento del caricamento, errori con «Riprova». */
export class PannelloModelli implements Pannello {
  readonly id = "modelli";
  readonly titolo = "Modelli";
  readonly elemento = h("div", { class: "pannello-corpo" });

  constructor(private readonly c: Contesto) {
    c.scena.su("modelli", () => this.aggiorna());
    c.scena.su("visibilita", () => this.aggiorna());
  }
  aggiorna(): void {
    const { scena } = this.c;
    sostituisci(this.elemento, this.c.versioni.length ? null : h("p", { class: "vuoto" }, "Nessun modello aperto."),
      this.c.versioni.map((v) => {
        const m = scena.modelli.get(v.id);
        const s = this.c.statoCaricamento(v.id);
        let conta = 0;
        if (m) for (const g of m.geometria) conta += g;
        return h("section", { class: "scheda" },
          h("div", { class: "scheda-testa" },
            m ? interruttore(v.titolo, !scena.modelliSpenti.has(v.id), (a) => scena.accendiModello(v.id, a))
              : h("span", { class: "forte" }, v.titolo),
            m && pulsante({ icona: "inquadra", titolo: `Inquadra ${v.titolo}`,
              su: () => void this.c.inquadra(new Map([[v.id, m.disegnabili(m.elementi.keys())]])) })),
          h("p", { class: "nota" }, [nomeDisciplina(v.disciplina), m?.schema, m && plurale(conta, "elemento", "elementi"),
            m && plurale(m.piani.length, "piano", "piani")].filter(Boolean).join(" · ")),
          s && s.stato !== "pronto" && s.stato !== "errore" && h("div", null,
            h("p", { class: "nota" }, s.testo),
            h("progress", s.quota == null ? { "aria-label": s.testo } : { value: s.quota, max: "1", "aria-label": s.testo })),
          s?.stato === "errore" && h("div", { class: "errore-riga", role: "alert" }, h("span", null, s.testo),
            pulsante({ testo: "Riprova", tipo: "testo", su: () => this.c.riprova(v.id) })));
      }));
  }
  mostra(): void {
    this.aggiorna();
  }
}
