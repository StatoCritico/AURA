import type { TipoMisura } from "../adattatore/misure";
import { h, numero, plurale, sostituisci } from "../ui/dom";
import { pulsante } from "../ui/comuni";
import type { Contesto, Pannello } from "./contesto";

const STRUMENTI: { tipo: TipoMisura; testo: string; aiuto: string }[] = [
  { tipo: "lunghezza", testo: "Lunghezza", aiuto: "Tocca il primo e il secondo punto. Il segno si aggancia a spigoli e vertici." },
  { tipo: "bordo", testo: "Spigolo", aiuto: "Tocca uno spigolo: si misura per intero." },
  { tipo: "area", testo: "Area", aiuto: "Tocca i vertici; doppio clic o Invio per chiudere l'area." },
  { tipo: "faccia", testo: "Faccia", aiuto: "Tocca una faccia: se ne misura l'area." },
  { tipo: "angolo", testo: "Angolo", aiuto: "Tocca il primo lato, il vertice e il secondo lato." },
  { tipo: "volume", testo: "Volume", aiuto: "Tocca gli elementi da sommare; un secondo tocco li toglie." },
];
const NOMI = { lunghezza: "Lunghezza", area: "Area", angolo: "Angolo", volume: "Volume" };

export class PannelloMisure implements Pannello {
  readonly id = "misure";
  readonly titolo = "Misure";
  readonly elemento = h("div", { class: "pannello-corpo" });

  constructor(private readonly c: Contesto) {
    c.misure.suCambio = () => this.aggiorna();
    this.aggiorna();
  }
  aggiorna(): void {
    const { misure, scena } = this.c;
    const s = STRUMENTI.find((x) => x.tipo === misure.attiva);
    const voci = misure.voci();
    let toccati = 0;
    if (misure.attiva === "volume") {
      const sel = new Map<string, Set<number>>();
      for (const [id, ids] of misure.volume.elementi) {
        const m = scena.modelli.get(id);
        if (!m) continue;
        toccati += ids.length;
        sel.set(id, new Set(ids.map((x) => m.posizione(x)!).filter((x) => x !== undefined)));
      }
      queueMicrotask(() => scena.seleziona(sel));
    }
    document.body.classList.toggle("mira", !!misure.attiva);
    sostituisci(this.elemento,
      h("div", { class: "azioni", role: "group", "aria-label": "Strumento di misura" }, STRUMENTI.map((x) =>
        pulsante({ testo: x.testo, tipo: "contorno", premuto: x.tipo === misure.attiva, guida: `misure-${x.tipo}`,
          su: () => misure.usa(misure.attiva === x.tipo ? null : x.tipo) }))),
      s ? h("p", { class: "nota" }, s.aiuto) : h("p", { class: "vuoto" }, "Scegli uno strumento."),
      misure.attiva === "area" && h("div", { class: "azioni" },
        pulsante({ testo: "Chiudi l'area", tipo: "tonale", su: () => misure.concludi() }),
        pulsante({ testo: "Annulla", tipo: "testo", su: () => misure.annulla() })),
      misure.attiva === "volume" && h("div", { class: "totale" }, h("strong", null, `${numero(misure.volume.valore, 3)} m³`),
        h("span", { class: "nota" }, plurale(toccati, "elemento", "elementi")),
        pulsante({ testo: "Azzera", tipo: "testo", su: () => misure.azzeraVolume() })),
      voci.length > 0 && h("ul", { class: "elenco" }, voci.map((v) => h("li", null,
        h("span", null, NOMI[v.tipo]), h("strong", null, v.valore),
        pulsante({ icona: "cestino", titolo: `Togli ${NOMI[v.tipo].toLowerCase()} ${v.valore}`, su: () => v.togli() })))),
      voci.length > 0 && pulsante({ testo: "Togli tutte le misure", tipo: "testo", guida: "misure-togli", su: () => misure.togliTutte() }));
  }
  nascondi(): void {
    this.c.misure.usa(null);
  }
}
