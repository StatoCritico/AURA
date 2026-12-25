import { h } from "./dom";

/**
 * Elenco a righe di altezza fissa che tiene nel documento solo le righe in vista: con centomila
 * righe restano poche decine di nodi. La riga attiva si sposta con le frecce (aria-activedescendant).
 */
export class ListaVirtuale<T> {
  readonly elemento: HTMLDivElement;
  #dentro: HTMLDivElement;
  #righe: T[] = [];
  #attiva = -1;
  #osserva: ResizeObserver;
  #id = `l${Math.random().toString(36).slice(2, 8)}`;

  constructor(private readonly o: {
    altezza: number;
    ruolo: "tree" | "listbox";
    etichetta: string;
    riga: (voce: T, posizione: number, attiva: boolean) => HTMLElement;
    tasto?: (e: KeyboardEvent, voce: T, posizione: number) => boolean;
    suAttiva?: (voce: T | null) => void;
    vuoto?: string;
  }) {
    this.#dentro = h("div", { class: "lista-dentro", role: "presentation" });
    this.elemento = h("div", {
      class: "lista", role: o.ruolo, tabindex: "0", "aria-label": o.etichetta,
      onscroll: () => this.#disegna(),
      onkeydown: (e: KeyboardEvent) => this.#tasto(e),
    }, this.#dentro);
    this.#osserva = new ResizeObserver(() => this.#disegna());
    this.#osserva.observe(this.elemento);
  }
  get righe(): readonly T[] {
    return this.#righe;
  }
  get attiva(): number {
    return this.#attiva;
  }
  imposta(righe: T[], attiva = -1): void {
    this.#righe = righe;
    this.#attiva = attiva < righe.length ? attiva : -1;
    this.#dentro.style.height = `${righe.length * this.o.altezza}px`;
    this.#disegna();
  }
  ridisegna(): void {
    this.#disegna();
  }
  attivaRiga(i: number, scorri = true): void {
    if (i < 0 || i >= this.#righe.length) return;
    this.#attiva = i;
    if (scorri) this.mostraRiga(i);
    this.#disegna();
    this.o.suAttiva?.(this.#righe[i]);
  }
  mostraRiga(i: number): void {
    const y = i * this.o.altezza;
    const e = this.elemento;
    if (y < e.scrollTop) e.scrollTop = y;
    else if (y + this.o.altezza > e.scrollTop + e.clientHeight) e.scrollTop = y + this.o.altezza - e.clientHeight;
  }
  #tasto(e: KeyboardEvent): void {
    // i pulsanti dentro la riga gestiscono da soli Invio e Spazio
    if (e.target !== this.elemento && ["Enter", " "].includes(e.key)) return;
    const n = this.#righe.length;
    if (!n) return;
    const pagina = Math.max(1, Math.floor(this.elemento.clientHeight / this.o.altezza) - 1);
    const salti: Record<string, number> = {
      ArrowDown: Math.min(n - 1, this.#attiva + 1), ArrowUp: Math.max(0, this.#attiva - 1),
      Home: 0, End: n - 1, PageDown: Math.min(n - 1, this.#attiva + pagina), PageUp: Math.max(0, this.#attiva - pagina),
    };
    if (e.key in salti) {
      e.preventDefault();
      this.attivaRiga(salti[e.key]);
      return;
    }
    if (this.#attiva >= 0 && this.o.tasto?.(e, this.#righe[this.#attiva], this.#attiva)) e.preventDefault();
  }
  #disegna(): void {
    const a = this.o.altezza;
    const da = Math.max(0, Math.floor(this.elemento.scrollTop / a) - 4);
    const n = Math.ceil((this.elemento.clientHeight || 400) / a) + 8;
    const nodi: HTMLElement[] = [];
    if (!this.#righe.length && this.o.vuoto) nodi.push(h("p", { class: "vuoto" }, this.o.vuoto));
    for (let i = da; i < Math.min(this.#righe.length, da + n); i++) {
      const r = this.o.riga(this.#righe[i], i, i === this.#attiva);
      r.id = `${this.#id}-${i}`;
      r.style.transform = `translateY(${i * a}px)`;
      r.style.height = `${a}px`;
      r.classList.add("riga");
      if (i === this.#attiva) r.classList.add("attiva");
      r.setAttribute("aria-posinset", String(i + 1));
      r.setAttribute("aria-setsize", String(this.#righe.length));
      nodi.push(r);
    }
    this.#dentro.replaceChildren(...nodi);
    if (this.#attiva >= da && this.#attiva < da + n) {
      this.elemento.setAttribute("aria-activedescendant", `${this.#id}-${this.#attiva}`);
    } else this.elemento.removeAttribute("aria-activedescendant");
  }
  chiudi(): void {
    this.#osserva.disconnect();
  }
}
