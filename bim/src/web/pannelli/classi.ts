import { nomeClasse, nomeDisciplina, nomeIfc } from "../dati/classi_it";
import type { Insieme, Modello } from "../dati/modello";
import { h, numero, plurale } from "../ui/dom";
import { icona } from "../ui/icone";
import { ListaVirtuale } from "../ui/lista";
import { pulsante } from "../ui/comuni";
import type { Contesto, Pannello } from "./contesto";

interface Nodo {
  chiave: string;
  livello: 1 | 2 | 3;
  modello: string;
  nome: string;
  sotto: string;
  voci: number[];
  quanti: number;
  figli: Nodo[];
}
type Stato = "true" | "false" | "mixed";

const normale = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

/** «Classi»: disciplina/modello → classe → tipo, con caselle a tre stati per accendere e spegnere. */
export class PannelloClassi implements Pannello {
  readonly id = "classi";
  readonly titolo = "Classi";
  readonly elemento: HTMLElement;
  #alberi: Nodo[] = [];
  #aperti = new Set<string>();
  #cerca: HTMLInputElement;
  #lista: ListaVirtuale<Nodo>;
  #solo: HTMLButtonElement;
  #conto: HTMLElement;
  #padre = new Map<string, Nodo>();

  constructor(private readonly c: Contesto) {
    this.#cerca = h("input", {
      type: "search", placeholder: "Cerca una classe o un tipo", "aria-label": "Cerca una classe o un tipo", "data-guida": "classi-cerca",
      oninput: () => this.#righe(),
    });
    this.#solo = pulsante({ testo: "Solo questa", tipo: "tonale", disabilitato: true,
      titolo: "Mostra solo la riga scelta", su: () => this.#soloAttiva() });
    this.#conto = h("p", { class: "nota conto", "aria-live": "polite" });
    this.#lista = new ListaVirtuale<Nodo>({
      altezza: 34, ruolo: "tree", etichetta: "Classi del modello",
      riga: (n, i) => this.#riga(n, i),
      tasto: (e, n) => this.#tasto(e, n),
      suAttiva: () => (this.#solo.disabled = this.#lista.attiva < 0),
      vuoto: "Nessuna classe trovata.",
    });
    this.elemento = h("div", { class: "pannello-corpo colonna" },
      this.#cerca,
      h("div", { class: "azioni", role: "group", "aria-label": "Accendi e spegni" },
        this.#solo,
        pulsante({ testo: "Tutte", tipo: "contorno", titolo: "Accendi tutte le classi", guida: "classi-tutte", su: () => c.scena.tutteLeVoci(true) }),
        pulsante({ testo: "Nessuna", tipo: "contorno", titolo: "Spegni tutte le classi", su: () => c.scena.tutteLeVoci(false) })),
      this.#lista.elemento, this.#conto);
    this.#lista.elemento.dataset.guida = "classi-lista";
    c.scena.su("modelli", () => this.#costruisci());
    c.scena.su("visibilita", () => this.#aggiorna());
    this.#costruisci();
  }

  #costruisci(): void {
    const prima = this.#lista?.righe[this.#lista.attiva]?.chiave;
    this.#padre.clear();
    this.#alberi = [...this.c.scena.modelli.values()].map((m) => this.#albero(m));
    // si apre il primo livello: le classi si vedono subito
    for (const a of this.#alberi) if (!this.#aperti.has(`visto ${a.chiave}`)) {
      this.#aperti.add(`visto ${a.chiave}`);
      this.#aperti.add(a.chiave);
    }
    this.#righe(prima);
  }
  #albero(m: Modello): Nodo {
    const radice: Nodo = {
      chiave: m.id, livello: 1, modello: m.id, nome: m.titolo, sotto: nomeDisciplina(m.disciplina),
      voci: [...m.voci.keys()], quanti: 0, figli: [],
    };
    const classi = new Map<string, Nodo>();
    m.voci.forEach((v, i) => {
      let c = classi.get(v.classe);
      if (!c) {
        c = {
          chiave: `${m.id}/${v.classe}`, livello: 2, modello: m.id, nome: nomeClasse(v.classe),
          sotto: nomeIfc(v.classe), voci: [], quanti: 0, figli: [],
        };
        classi.set(v.classe, c);
        this.#padre.set(c.chiave, radice);
      }
      const t: Nodo = {
        chiave: `${m.id}/${v.chiave}`, livello: 3, modello: m.id, nome: v.tipo, sotto: "", voci: [i],
        quanti: v.elementi.length, figli: [],
      };
      this.#padre.set(t.chiave, c);
      c.voci.push(i);
      c.quanti += v.elementi.length;
      c.figli.push(t);
    });
    const ordine = (a: Nodo, b: Nodo) => a.nome.localeCompare(b.nome, "it", { numeric: true });
    radice.figli = [...classi.values()].sort(ordine);
    for (const c of radice.figli) {
      c.figli.sort(ordine);
      radice.quanti += c.quanti;
    }
    return radice;
  }

  #righe(attiva?: string): void {
    const cerca = normale(this.#cerca.value.trim());
    const tiene = (n: Nodo) => !cerca || normale(`${n.nome} ${n.sotto}`).includes(cerca);
    const r: Nodo[] = [];
    for (const a of this.#alberi) {
      const classi: Nodo[] = [];
      for (const c of a.figli) {
        const suo = tiene(c);
        const tipi = c.figli.filter((t) => tiene(t));
        if (!suo && !tipi.length) continue;
        classi.push(c);
        // cercando un tipo il ramo si apre da solo
        if (cerca ? tipi.length && (!suo || this.#aperti.has(c.chiave)) : this.#aperti.has(c.chiave)) {
          classi.push(...(cerca && !suo ? tipi : c.figli));
        }
      }
      if (cerca && !classi.length && !tiene(a)) continue;
      r.push(a);
      if (cerca || this.#aperti.has(a.chiave)) r.push(...classi);
    }
    const k = attiva ?? this.#lista.righe[this.#lista.attiva]?.chiave;
    this.#lista.imposta(r, k ? r.findIndex((n) => n.chiave === k) : -1);
    this.#solo.disabled = this.#lista.attiva < 0;
    this.#aggiorna();
  }
  #aggiorna(): void {
    this.#lista.ridisegna();
    const { visibili, totale } = this.c.scena.contaVisibili();
    this.#conto.textContent = totale ? `${numero(visibili)} elementi visibili su ${numero(totale)}` : "Nessun modello aperto.";
  }

  #stato(n: Nodo): Stato {
    if (this.c.scena.modelliSpenti.has(n.modello)) return "false";
    const spente = this.c.scena.vociSpente.get(n.modello);
    let s = 0;
    for (const v of n.voci) if (spente?.has(v)) s++;
    return s === 0 ? "true" : s === n.voci.length ? "false" : "mixed";
  }
  #cambia(n: Nodo): void {
    const acceso = this.#stato(n) === "true";
    if (acceso) this.c.scena.spegniVoci(n.modello, n.voci);
    else {
      if (this.c.scena.modelliSpenti.has(n.modello)) {
        // il modello era spento: si riaccende solo ciò che si è chiesto
        const m = this.c.scena.modelli.get(n.modello)!;
        this.c.scena.vociSpente.set(n.modello, new Set(m.voci.keys()));
        this.c.scena.modelliSpenti.delete(n.modello);
      }
      this.c.scena.accendiVoci(n.modello, n.voci);
    }
  }
  #apri(n: Nodo, aperto?: boolean): void {
    if (!n.figli.length) return;
    if (aperto ?? !this.#aperti.has(n.chiave)) this.#aperti.add(n.chiave);
    else this.#aperti.delete(n.chiave);
    this.#righe();
  }
  #soloNodo(n: Nodo): void {
    this.c.scena.soloVoci(new Map([[n.modello, n.voci]]));
    void this.c.inquadra(this.#elementi(n));
  }
  #soloAttiva(): void {
    const n = this.#lista.righe[this.#lista.attiva];
    if (n) this.#soloNodo(n);
  }
  #elementi(n: Nodo): Insieme {
    const m = this.c.scena.modelli.get(n.modello)!;
    return new Map([[n.modello, m.disegnabili(n.voci.flatMap((v) => m.voci[v].elementi))]]);
  }

  #riga(n: Nodo, i: number): HTMLElement {
    const stato = this.#stato(n);
    const aperto = this.#aperti.has(n.chiave) || (!!this.#cerca.value && n.livello === 1);
    const casella = h("span", {
      class: "casella", "data-stato": stato, title: stato === "true" ? "Spegni" : "Accendi",
      onclick: (e: MouseEvent) => {
        e.stopPropagation();
        this.#lista.attivaRiga(i, false);
        this.#cambia(n);
      },
    }, stato === "true" ? icona("ok", 14) : stato === "mixed" ? h("span", { class: "trattino" }) : null);
    const conto = n.livello === 3 || n.quanti ? numero(n.quanti) : "";
    return h("div", {
      class: `ramo livello${n.livello} ${stato === "false" ? "spento" : ""}`, role: "treeitem",
      "aria-level": n.livello, "aria-checked": stato,
      "aria-expanded": n.figli.length ? String(aperto) : undefined,
      "aria-label": `${n.nome}${n.sotto ? `, ${n.sotto}` : ""}, ${plurale(n.quanti, "elemento", "elementi")}`,
      onclick: () => this.#lista.attivaRiga(i, false),
      ondblclick: () => this.#apri(n),
    },
    n.figli.length
      ? h("button", {
          type: "button", class: `apri ${aperto ? "aperto" : ""}`, tabindex: "-1",
          "aria-label": aperto ? "Chiudi il ramo" : "Apri il ramo",
          onclick: (e: MouseEvent) => {
            e.stopPropagation();
            this.#apri(n);
          },
        }, icona("freccia", 16))
      : h("span", { class: "apri" }),
    casella,
    h("span", { class: "ramo-nome", title: `${n.nome}${n.sotto ? ` · ${n.sotto}` : ""}` }, n.nome,
      n.sotto && n.sotto !== n.nome && h("span", { class: "ramo-sotto" }, n.sotto)),
    h("button", {
      type: "button", class: "solo", tabindex: "-1", title: `Mostra solo «${n.nome}»`, "aria-label": `Mostra solo ${n.nome}`,
      onclick: (e: MouseEvent) => {
        e.stopPropagation();
        this.#lista.attivaRiga(i, false);
        this.#soloNodo(n);
      },
    }, "Solo"),
    h("span", { class: "conta" }, conto));
  }
  #tasto(e: KeyboardEvent, n: Nodo): boolean {
    switch (e.key) {
      case " ":
        this.#cambia(n);
        return true;
      case "Enter":
        this.#soloNodo(n);
        return true;
      case "ArrowRight":
        if (n.figli.length && !this.#aperti.has(n.chiave)) this.#apri(n, true);
        else if (n.figli.length) this.#lista.attivaRiga(this.#lista.attiva + 1);
        return true;
      case "ArrowLeft":
        if (n.figli.length && this.#aperti.has(n.chiave)) this.#apri(n, false);
        else {
          const p = this.#padre.get(n.chiave);
          const i = p ? this.#lista.righe.findIndex((x) => x.chiave === p.chiave) : -1;
          if (i >= 0) this.#lista.attivaRiga(i);
        }
        return true;
      default:
        return false;
    }
  }
  /** Porta in vista la classe di un elemento (dal pannello delle proprietà). */
  mostraElemento(modello: string, i: number): void {
    const m = this.c.scena.modelli.get(modello);
    const v = m && m.voceDi[i] >= 0 ? m.voci[m.voceDi[i]] : null;
    if (!v) return;
    this.#cerca.value = "";
    this.#aperti.add(modello);
    this.#aperti.add(`${modello}/${v.classe}`);
    this.#righe(`${modello}/${v.chiave}`);
    this.#lista.mostraRiga(this.#lista.attiva);
  }
}
