import { nomeClasse, nomeIfc } from "../dati/classi_it";
import { eSpaziale, type Insieme, type Modello, type NodoAlbero } from "../dati/modello";
import { h, numero } from "../ui/dom";
import { icona } from "../ui/icone";
import { ListaVirtuale } from "../ui/lista";
import { pulsante } from "../ui/comuni";
import type { Contesto, Pannello } from "./contesto";

interface Voce {
  modello: Modello;
  nodo: NodoAlbero;
  livello: number;
  chiave: string;
  contenuti: number;
}
/** Struttura spaziale: progetto → sito → edificio → piano → elementi. */
export class PannelloStruttura implements Pannello {
  readonly id = "struttura";
  readonly titolo = "Struttura e piani";
  readonly elemento: HTMLElement;
  #lista: ListaVirtuale<Voce>;
  #aperti = new Set<string>();
  #nomi = new Map<string, string>();
  #conta = new WeakMap<NodoAlbero, number>();
  #azioni: HTMLButtonElement[];

  constructor(private readonly c: Contesto, private readonly pianta: (m: Modello, piano: number) => void) {
    this.#lista = new ListaVirtuale<Voce>({
      altezza: 34, ruolo: "tree", etichetta: "Struttura spaziale", vuoto: "Il modello non ha una struttura spaziale.",
      riga: (v, i, attiva) => this.#riga(v, i, attiva),
      tasto: (e, v) => this.#tasto(e, v),
      suAttiva: () => this.#abilita(),
    });
    const su = (f: (s: Insieme) => void) => () => {
      const v = this.#lista.righe[this.#lista.attiva];
      if (v) f(this.#insieme(v));
    };
    this.#azioni = [
      pulsante({ testo: "Isola", tipo: "tonale", guida: "struttura-isola", su: su((s) => { c.scena.isola(s); void c.inquadra(s); }) }),
      pulsante({ testo: "Nascondi", tipo: "contorno", su: su((s) => c.scena.nascondi(s)) }),
      pulsante({ testo: "Pianta", tipo: "contorno", titolo: "Apri la pianta di questo piano", su: () => {
        const v = this.#lista.righe[this.#lista.attiva];
        const p = v ? this.#piano(v) : -1;
        if (p >= 0) this.pianta(v.modello, p);
      } }),
    ];
    this.elemento = h("div", { class: "pannello-corpo colonna" },
      h("div", { class: "azioni", role: "group", "aria-label": "Azioni sulla riga scelta" }, this.#azioni),
      this.#lista.elemento);
    this.#lista.elemento.dataset.guida = "struttura-lista";
    c.scena.su("modelli", () => void this.#prepara());
    c.scena.su("visibilita", () => this.#lista.ridisegna());
    this.#abilita();
  }
  #abilita(): void {
    const v = this.#lista.righe[this.#lista.attiva];
    this.#azioni[0].disabled = this.#azioni[1].disabled = !v;
    this.#azioni[2].disabled = !v || this.#piano(v) < 0;
  }
  #piano(v: Voce): number {
    return v.modello.piani.findIndex((p) => p.id === v.nodo.id);
  }
  async #prepara(): Promise<void> {
    for (const m of this.c.scena.modelli.values()) {
      if (!m.albero || this.#aperti.has(`visto ${m.id}`)) continue;
      this.#aperti.add(`visto ${m.id}`);
      const mancano: number[] = [];
      // si aprono progetto, sito ed edificio: i piani si vedono subito
      const pila = [m.albero];
      while (pila.length) {
        const n = pila.pop()!;
        if (!eSpaziale(n.classe)) continue;
        const i = m.posizione(n.id);
        const piano = m.piani.find((p) => p.id === n.id);
        if (piano) this.#nomi.set(`${m.id}/${n.id}`, piano.nome);
        else if (i === undefined || !m.elementi[i].nome) mancano.push(n.id);
        if (!/STOREY|SPACE/i.test(n.classe)) this.#aperti.add(`${m.id}/${n.id}`);
        pila.push(...n.figli);
      }
      if (mancano.length) {
        for (const [id, nome] of await this.c.motore.nomi(m.id, mancano).catch(() => new Map<number, string>())) {
          if (nome) this.#nomi.set(`${m.id}/${id}`, nome);
        }
      }
    }
    this.#righe();
  }
  #quanti(m: Modello, n: NodoAlbero): number {
    const noto = this.#conta.get(n);
    if (noto !== undefined) return noto;
    // visita in profondità senza ricorsione, dal basso
    const ordine: NodoAlbero[] = [];
    const pila = [n];
    while (pila.length) {
      const x = pila.pop()!;
      ordine.push(x);
      pila.push(...x.figli);
    }
    for (const x of ordine.reverse()) {
      const i = m.posizione(x.id);
      let q = i !== undefined && m.geometria[i] ? 1 : 0;
      for (const f of x.figli) q += this.#conta.get(f) ?? 0;
      this.#conta.set(x, q);
    }
    return this.#conta.get(n)!;
  }
  #righe(): void {
    const prima = this.#lista.righe[this.#lista.attiva]?.chiave;
    const r: Voce[] = [];
    for (const m of this.c.scena.modelli.values()) {
      if (!m.albero) continue;
      const pila: [NodoAlbero, number][] = [[m.albero, 1]];
      while (pila.length) {
        const [n, livello] = pila.pop()!;
        const chiave = `${m.id}/${n.id}`;
        r.push({ modello: m, nodo: n, livello, chiave, contenuti: this.#quanti(m, n) });
        if (this.#aperti.has(chiave)) {
          const figli = this.#ordina(m, n.figli);
          for (let i = figli.length - 1; i >= 0; i--) pila.push([figli[i], livello + 1]);
        }
      }
    }
    this.#lista.imposta(r, prima ? r.findIndex((v) => v.chiave === prima) : -1);
    this.#abilita();
  }
  /** I piani dall'alto in basso come nell'edificio, gli elementi per classe e nome. */
  #ordina(m: Modello, figli: NodoAlbero[]): NodoAlbero[] {
    const quota = new Map(m.piani.map((p) => [p.id, p.quota ?? 0]));
    return [...figli].sort((a, b) => {
      if (quota.has(a.id) && quota.has(b.id)) return quota.get(b.id)! - quota.get(a.id)!;
      return a.classe.localeCompare(b.classe) || this.#nome(m, a).localeCompare(this.#nome(m, b), "it", { numeric: true });
    });
  }
  #nome(m: Modello, n: NodoAlbero): string {
    const noto = this.#nomi.get(`${m.id}/${n.id}`);
    if (noto) return noto;
    const i = m.posizione(n.id);
    return i === undefined ? nomeClasse(n.classe) : m.nome(i);
  }
  #insieme(v: Voce): Insieme {
    const s = new Set<number>();
    const pila = [v.nodo];
    while (pila.length) {
      const n = pila.pop()!;
      const i = v.modello.posizione(n.id);
      if (i !== undefined && v.modello.geometria[i]) s.add(i);
      pila.push(...n.figli);
    }
    return new Map([[v.modello.id, s]]);
  }
  #apri(v: Voce, aperto?: boolean): void {
    if (!v.nodo.figli.length) return;
    if (aperto ?? !this.#aperti.has(v.chiave)) this.#aperti.add(v.chiave);
    else this.#aperti.delete(v.chiave);
    this.#righe();
  }
  #scegli(v: Voce, i: number): void {
    this.#lista.attivaRiga(i, false);
    if (!eSpaziale(v.nodo.classe)) this.c.scena.seleziona(this.#insieme(v));
  }
  #riga(v: Voce, i: number, attiva: boolean): HTMLElement {
    const n = v.nodo;
    const aperto = this.#aperti.has(v.chiave);
    const piano = v.modello.piani.find((p) => p.id === n.id);
    const nome = this.#nome(v.modello, n);
    return h("div", {
      class: "ramo", role: "treeitem", "aria-level": v.livello, "aria-selected": attiva,
      "aria-expanded": n.figli.length ? String(aperto) : undefined,
      style: `padding-left:${4 + (v.livello - 1) * 14}px`,
      onclick: () => this.#scegli(v, i),
      ondblclick: () => (n.figli.length && eSpaziale(n.classe) ? this.#apri(v) : void this.c.inquadra(this.#insieme(v))),
    },
    n.figli.length
      ? h("button", { type: "button", class: `apri ${aperto ? "aperto" : ""}`, tabindex: "-1",
          "aria-label": aperto ? "Chiudi il ramo" : "Apri il ramo",
          onclick: (e: MouseEvent) => { e.stopPropagation(); this.#apri(v); } }, icona("freccia", 16))
      : h("span", { class: "apri" }),
    h("span", { class: "ramo-nome", title: `${nome} · ${nomeIfc(n.classe)}` }, nome,
      h("span", { class: "ramo-sotto" }, piano?.quota != null ? `quota ${numero(piano.quota, 2)} m` : nomeClasse(n.classe))),
    h("span", { class: "conta" }, n.figli.length ? numero(v.contenuti) : ""));
  }
  #tasto(e: KeyboardEvent, v: Voce): boolean {
    if (e.key === "ArrowRight") {
      if (v.nodo.figli.length && !this.#aperti.has(v.chiave)) this.#apri(v, true);
      else if (v.nodo.figli.length) this.#lista.attivaRiga(this.#lista.attiva + 1);
      return true;
    }
    if (e.key === "ArrowLeft") {
      if (this.#aperti.has(v.chiave)) this.#apri(v, false);
      else {
        for (let i = this.#lista.attiva - 1; i >= 0; i--) {
          if (this.#lista.righe[i].livello < v.livello) {
            this.#lista.attivaRiga(i);
            break;
          }
        }
      }
      return true;
    }
    if (e.key === "Enter" || e.key === " ") {
      this.c.scena.seleziona(this.#insieme(v));
      return true;
    }
    return false;
  }
}
