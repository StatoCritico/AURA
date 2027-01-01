import { api } from "../api";
import { nomeClasse } from "../dati/classi_it";
import type { Insieme } from "../dati/modello";
import { quanti } from "../dati/modello";
import { campiDi, type CampoRicerca, nomeCampo, suggerimenti } from "../dati/valori";
import type { Filtro, Operatore, RicercaSalvata, RichiestaEsplora, RispostaEsplora, RiferimentoElemento } from "../tipi";
import { inFinestra, invia } from "../messaggi";
import { h, messaggioErrore, numero, plurale, scaricaFile, sostituisci } from "../ui/dom";
import { avviso, chiediTitolo, conferma, pulsante, scelta } from "../ui/comuni";
import { valoreLeggibile } from "./proprieta";
import type { Contesto, Pannello } from "./contesto";

const OPERATORI: { valore: Operatore; testo: string }[] = [
  { valore: "=", testo: "è uguale a" }, { valore: "!=", testo: "è diverso da" }, { valore: "contiene", testo: "contiene" },
  { valore: ">", testo: "maggiore di" }, { valore: ">=", testo: "almeno" }, { valore: "<", testo: "minore di" },
  { valore: "<=", testo: "al massimo" }, { valore: "esiste", testo: "è presente" }, { valore: "manca", testo: "manca" },
];
const PER_PAGINA = 100;
const senzaValore = (op: Operatore) => op === "esiste" || op === "manca";

/** «Esplora»: filtri, tabella dei risultati (a pagine, dal server), evidenzia e isola, ricerche salvate, esporta. */
export class PannelloEsplora implements Pannello {
  readonly id = "esplora";
  readonly titolo = "Esplora";
  readonly largo = true;
  readonly elemento: HTMLElement;
  #filtri: Filtro[] = [{ campo: "classe", op: "=", valore: "" }];
  #modo: "tutti" | "uno" = "tutti";
  #raggruppa = "";
  #campi: CampoRicerca[] = [];
  #modelli = "";
  #righeFiltro = h("div", { class: "filtri", "data-guida": "esplora-filtri" });
  #opzioni = h("div", { class: "azioni" });
  #salvate = h("div");
  #esito = h("div", { class: "esito", "aria-live": "polite" });
  #risposta: RispostaEsplora | null = null;
  #richiesta: RichiestaEsplora | null = null;
  #pagina = 1;
  #giro = 0;
  #ricerche: RicercaSalvata[] = [];

  constructor(private readonly c: Contesto) {
    this.elemento = h("div", { class: "pannello-corpo" }, this.#salvate,
      h("form", { onsubmit: (e: Event) => { e.preventDefault(); void this.#cerca(1); } }, this.#righeFiltro, this.#opzioni),
      this.#esito);
  }
  mostra(): void {
    const id = [...this.c.scena.modelli.keys()].join();
    if (id !== this.#modelli) {
      this.#modelli = id;
      this.#campi = campiDi(this.c.scena.modelli.values());
    }
    this.#disegnaFiltri();
    void this.#leggiSalvate();
  }

  #disegnaFiltri(): void {
    const gruppi = () => {
      const g = new Map<string, HTMLElement>();
      for (const c of this.#campi) {
        let x = g.get(c.gruppo);
        if (!x) g.set(c.gruppo, (x = h("optgroup", { label: c.gruppo })));
        x.append(h("option", { value: c.campo }, c.testo));
      }
      return [...g.values()];
    };
    sostituisci(this.#righeFiltro, this.#filtri.map((f, i) => {
      const lista = h("datalist", { id: `suggerimenti-${i}` });
      const riempi = () => sostituisci(lista, suggerimenti(this.c.scena.modelli.values(), f.campo)
        .map((s) => h("option", { value: s.valore }, s.testo)));
      const campo = h("select", { "aria-label": `Campo del filtro ${i + 1}`, onchange: () => {
        f.campo = campo.value;
        f.valore = "";
        this.#disegnaFiltri();
      } }, gruppi(),
      // il campo di una ricerca salvata può non esserci nei modelli aperti: si mostra lo stesso
      !this.#campi.some((c) => c.campo === f.campo) && h("option", { value: f.campo }, `${f.campo} (non in questi modelli)`));
      campo.value = f.campo;
      const valore = h("input", {
        type: "text", value: f.valore ?? "", placeholder: "valore", list: lista.id, "aria-label": `Valore del filtro ${i + 1}`,
        onfocus: riempi, oninput: () => (f.valore = valore.value),
      });
      return h("div", { class: "filtro", role: "group", "aria-label": `Filtro ${i + 1}` }, campo,
        scelta(OPERATORI, f.op, (v) => { f.op = v; this.#disegnaFiltri(); }, `Confronto del filtro ${i + 1}`),
        senzaValore(f.op) ? h("span") : valore, lista,
        pulsante({ icona: "chiudi", titolo: "Togli il filtro", disabilitato: this.#filtri.length === 1,
          su: () => { this.#filtri.splice(i, 1); this.#disegnaFiltri(); } }));
    }));
    sostituisci(this.#opzioni,
      pulsante({ testo: "Aggiungi filtro", icona: "piu", tipo: "testo",
        su: () => { this.#filtri.push({ campo: "nome", op: "contiene", valore: "" }); this.#disegnaFiltri(); } }),
      this.#filtri.length > 1 && scelta([{ valore: "tutti", testo: "Valgono tutti" }, { valore: "uno", testo: "Ne basta uno" }],
        this.#modo, (v) => (this.#modo = v), "Come si combinano i filtri"),
      scelta([{ valore: "", testo: "Senza raggruppare" },
        ...["classe", "tipo", "piano", "materiale"].map((v) => ({ valore: v, testo: `Raggruppa per ${nomeCampo(v).toLowerCase()}` }))],
      this.#raggruppa, (v) => (this.#raggruppa = v), "Raggruppa"),
      h("button", { type: "submit", class: "pulsante pieno", "data-guida": "esplora-cerca" }, "Cerca"));
  }
  #prepara(): RichiestaEsplora | null {
    const filtri = this.#filtri
      .filter((f) => senzaValore(f.op) || String(f.valore ?? "").trim() !== "")
      .map((f) => (senzaValore(f.op) ? { campo: f.campo, op: f.op } : { ...f, valore: String(f.valore).trim() }));
    const versioni = [...this.c.scena.modelli.keys()];
    if (!versioni.length) {
      avviso("Nessun modello aperto in cui cercare.", "errore");
      return null;
    }
    return { versioni, filtri, modo: this.#modo, ...(this.#raggruppa ? { raggruppa: this.#raggruppa } : {}) };
  }
  async #cerca(pagina: number): Promise<void> {
    const r = pagina === 1 ? this.#prepara() : this.#richiesta;
    if (!r) return;
    const giro = ++this.#giro;
    this.#richiesta = r;
    if (pagina === 1) sostituisci(this.#esito, h("p", { class: "nota" }, "Cerco…"));
    try {
      const x = await api.esplora({ ...r, pagina, per_pagina: PER_PAGINA });
      if (giro !== this.#giro) return;
      this.#pagina = pagina;
      this.#risposta = x;
      this.#disegnaEsito();
    } catch (e) {
      if (giro === this.#giro) {
        this.#risposta = null;
        sostituisci(this.#esito, h("p", { class: "errore-riga", role: "alert" }, `Ricerca non riuscita: ${messaggioErrore(e)}`));
      }
    }
  }
  /** Tutti gli elementi trovati, non solo la pagina che si vede. */
  async #tutti(): Promise<Insieme> {
    const x = this.#risposta!;
    if (x.totale <= x.righe.length) return this.c.scena.daRiferimenti(x.righe as unknown as RiferimentoElemento[]);
    const r = await api.esplora({ ...this.#richiesta!, pagina: 1, per_pagina: 1, con_guid: true });
    if (!r.elementi) throw new Error("il server non ha dato l'elenco completo");
    return this.c.scena.daRiferimenti(r.elementi);
  }
  async #suTutti(f: (s: Insieme) => void): Promise<void> {
    try {
      const s = await this.#tutti();
      if (!quanti(s)) return avviso("Gli elementi trovati non sono nei modelli aperti.");
      f(s);
      await this.c.inquadra(s);
    } catch (e) {
      avviso(`Elementi non evidenziati: ${messaggioErrore(e)}`, "errore");
    }
  }
  #disegnaEsito(): void {
    const x = this.#risposta!;
    const colonne = (x.colonne?.length ? x.colonne : ["classe", "nome", "piano"])
      .map((c) => (typeof c === "string" ? { chiave: c, titolo: nomeCampo(c) } : { chiave: c.chiave, titolo: c.titolo ?? nomeCampo(c.chiave) }));
    const pagine = Math.max(1, Math.ceil(x.totale / PER_PAGINA));
    const cella = (chiave: string, v: unknown) => (chiave === "classe" && v ? nomeClasse(String(v)) : valoreLeggibile(v));
    sostituisci(this.#esito,
      h("div", { class: "azioni", "data-guida": "esplora-risultati" }, h("strong", null, plurale(x.totale, "elemento trovato", "elementi trovati")),
        x.totale > 0 && [
          pulsante({ testo: "Evidenzia", tipo: "tonale", su: () => void this.#suTutti((s) => this.c.scena.seleziona(s)) }),
          pulsante({ testo: "Isola", tipo: "tonale", guida: "esplora-isola", su: () => void this.#suTutti((s) => this.c.scena.isola(s)) }),
          pulsante({ testo: "Mostra tutto", tipo: "testo", su: () => { this.c.scena.seleziona(new Map()); this.c.scena.mostraTutto(); } }),
          // per il server esportare richiede il permesso «usa»
          this.c.puoScrivere() && h("span", { class: "gruppo-esporta" }, h("span", { class: "nota" }, "Esporta"),
            (["csv", "xlsx", "json"] as const).map((f) =>
              pulsante({ testo: f.toUpperCase(), tipo: "contorno", titolo: `Scarica in ${f.toUpperCase()}`, su: () => void this.#esporta(f) }))),
          // la finestra è dell'app: nella finestra a parte non c'è
          this.c.puoScrivere() && !inFinestra && pulsante({ testo: "Correggi in Excel", tipo: "contorno", titolo: "Esporta i dati di questi elementi, correggili in Excel e crea una versione nuova del modello",
            su: () => { const { versioni, filtri, modo } = this.#richiesta!; invia({ tipo: "correggi", ricerca: { versioni, filtri, modo, totale: x.totale } }); } }),
        ]),
      x.gruppi?.length ? h("details", { open: true, class: "gruppi" }, h("summary", null, `Gruppi per ${nomeCampo(this.#richiesta?.raggruppa ?? "").toLowerCase()}`),
        h("div", { class: "scorri" }, h("table", { class: "tabella" },
          h("thead", null, h("tr", null, h("th", null, nomeCampo(this.#richiesta?.raggruppa ?? "")), h("th", { class: "num" }, "Elementi"),
            h("th", null, "Quantità"))),
          h("tbody", null, x.gruppi.slice(0, 200).map((g) => h("tr", null,
            h("td", null, cella(this.#richiesta?.raggruppa ?? "", g.valore)), h("td", { class: "num" }, numero(g.conteggio)),
            h("td", null, Object.entries(g.quantita ?? {}).slice(0, 4).map(([k, v]) => `${k}: ${numero(v, 2)}`).join(" · ") || "–"))))),
        x.gruppi.length > 200 && h("p", { class: "nota" }, `Primi 200 gruppi su ${numero(x.gruppi.length)}: l'esportazione li contiene tutti.`))) : null,
      x.righe.length > 0 && h("div", { class: "scorri" }, h("table", { class: "tabella cliccabile" },
        h("thead", null, h("tr", null, colonne.map((c) => h("th", { scope: "col" }, c.titolo)))),
        h("tbody", null, x.righe.map((r) => h("tr", {
          tabindex: "0", title: "Mostra nel modello",
          onclick: () => this.#vai(r), onkeydown: (e: KeyboardEvent) => { if (e.key === "Enter") this.#vai(r); },
        }, colonne.map((c) => h("td", null, cella(c.chiave, r[c.chiave])))))))),
      pagine > 1 && h("div", { class: "pagine" },
        pulsante({ testo: "Precedente", tipo: "testo", disabilitato: this.#pagina <= 1, su: () => void this.#cerca(this.#pagina - 1) }),
        h("span", null, `Pagina ${numero(this.#pagina)} di ${numero(pagine)}`),
        pulsante({ testo: "Successiva", tipo: "testo", disabilitato: this.#pagina >= pagine, su: () => void this.#cerca(this.#pagina + 1) })));
  }
  #vai(r: Record<string, unknown>): void {
    const s = this.c.scena.daRiferimenti([r as unknown as RiferimentoElemento]);
    if (!quanti(s)) return avviso("L'elemento non è nei modelli aperti.");
    this.c.scena.seleziona(s);
    void this.c.inquadra(s);
  }
  async #esporta(formato: "csv" | "xlsx" | "json"): Promise<void> {
    try {
      const { nome, dati } = await api.esporta(this.#richiesta!, formato);
      scaricaFile(nome, dati);
    } catch (e) {
      avviso(`Esportazione non riuscita: ${messaggioErrore(e)}`, "errore");
    }
  }

  async #leggiSalvate(): Promise<void> {
    try {
      this.#ricerche = await api.ricerche();
    } catch (e) {
      sostituisci(this.#salvate, h("p", { class: "nota" }, `Ricerche salvate non lette: ${messaggioErrore(e)}`));
      return;
    }
    sostituisci(this.#salvate, h("div", { class: "azioni" },
      this.#ricerche.length > 0 && (() => {
        const s = h("select", { "aria-label": "Ricerche salvate", onchange: () => {
          const r = this.#ricerche.find((x) => x.id === s.value);
          if (r) this.#apri(r);
          elimina.disabled = !r;
        } }, h("option", { value: "" }, "Ricerche salvate…"), this.#ricerche.map((r) => h("option", { value: r.id }, r.titolo)));
        const elimina = pulsante({ icona: "cestino", titolo: "Elimina la ricerca scelta", disabilitato: true, su: () => {
          const r = this.#ricerche.find((x) => x.id === s.value);
          if (r) conferma("Elimina la ricerca", `Elimino «${r.titolo}»?`, "Elimina", () => void api.togliRicerca(r.id)
            .then(() => this.#leggiSalvate()).catch((e) => avviso(`Ricerca non eliminata: ${messaggioErrore(e)}`, "errore")));
        } });
        return [s, this.c.puoScrivere() && elimina];
      })(),
      this.c.puoScrivere() && pulsante({ testo: "Salva la ricerca", icona: "salva", tipo: "testo",
        su: () => chiediTitolo("Salva la ricerca", "", (t, condivisa) => void this.#salva(t, condivisa)) })));
  }
  #apri(r: RicercaSalvata): void {
    this.#filtri = r.dati.filtri?.length ? structuredClone(r.dati.filtri) : [{ campo: "classe", op: "=", valore: "" }];
    this.#modo = r.dati.modo === "uno" ? "uno" : "tutti";
    this.#raggruppa = r.dati.raggruppa ?? "";
    this.#disegnaFiltri();
    void this.#cerca(1);
  }
  async #salva(titolo: string, condivisa: boolean): Promise<void> {
    const r = this.#prepara();
    if (!r) return;
    try {
      await api.salvaRicerca({ titolo, condivisa, dati: { filtri: r.filtri, modo: r.modo, raggruppa: r.raggruppa } });
      avviso("Ricerca salvata.");
      await this.#leggiSalvate();
    } catch (e) {
      avviso(`Ricerca non salvata: ${messaggioErrore(e)}`, "errore");
    }
  }
}
