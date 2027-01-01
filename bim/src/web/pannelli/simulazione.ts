import { type Insieme, quanti } from "../dati/modello";
import type { Colorazione } from "../dati/scena";
import {
  ASPETTO, type Attivita, type Collegamento, CONFRONTO, conta, confronto, dataIt, type EsitoConfronto, type Fotogramma, ORIGINE, periodo, previsto, previstoEuro, salAllaData, type Simulazione,
  Simulatore, type Stato, statoAttivita, TIPI, type TipoAttivita,
} from "../dati/simulazione";
import { apiSimulazione as api, type CambioElementi, type ContrattoSimulabile } from "../dati/simulazione_api";
import { avviso, campo, conferma, interruttore, pulsante, scelta } from "../ui/comuni";
import { h, messaggioErrore, nomeFile, numero, plurale, scaricaFile, sostituisci } from "../ui/dom";
import type { Contesto, Pannello } from "./contesto";
import { immagineAllaData } from "./simulazione_immagine";
import { BarraTempo } from "./simulazione_barra";
import { chiediDalComputo } from "./simulazione_computo";
import { EditorRegola } from "./simulazione_regola";

const MOSTRATE = 200;
const MEMORIA = "aura.bim.simulazione";
export const euro = (v: string | null | undefined): string =>
  v == null ? "–" : `${Number(v).toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: "always" })} €`;
const percento = (n: number | null): string => (n === null ? "–" : `${numero(n, 0)}%`);
export const nomeAttivita = (a: { codice: string; nome: string }): string => `${a.codice} ${a.nome}`;

/** «Simulazione»: le attività del cronoprogramma legate agli elementi, e il modello com'è a una data. */
export class PannelloSimulazione implements Pannello {
  readonly id = "simulazione";
  readonly titolo = "Simulazione dei lavori";
  readonly elemento: HTMLElement;
  /** data, riproduzione e importi: sopra il modello, resta anche a pannello chiuso */
  readonly barra: BarraTempo;

  #contratti: ContrattoSimulabile[] = [];
  #contratto: number | null = null;
  #dati: Simulazione | null = null;
  #simulatore: Simulatore | null = null;
  #modelli = "";
  #giro = 0;
  #errore = "";
  #lavora = false;
  #accesa = false;
  /** colori da rimettere quando si esce */
  #prima: Colorazione | null = null;
  #trasparenti = false;
  #confronto = false;
  #cerca = "";
  #aperta: string | null = null;

  #testa = h("div", { class: "pila" });
  #stato = h("div", { class: "pila", "aria-live": "polite" });
  #data = h("div", { class: "pila" });
  #attivita = h("div", { class: "pila" });
  #scelta = h("div");

  constructor(private readonly c: Contesto) {
    this.elemento = h("div", { class: "pannello-corpo" }, this.#testa, this.#stato, this.#data, this.#attivita);
    this.barra = new BarraTempo((giorno) => this.#mostra(giorno), () => this.spegni());
    c.scena.su("selezione", () => this.#disegnaScelta());
    c.scena.su("colori", () => {
      // un altro strumento ha cambiato i colori (lente, vista salvata…): la simulazione lascia il posto
      if (this.#accesa && c.scena.colorazioneScelta?.origine !== ORIGINE) this.#chiudi();
    });
    c.scena.su("modelli", () => {
      if (this.#chiaveModelli() === this.#modelli || !this.#contratto) return;
      if (this.#accesa) this.spegni();
      this.#dati = this.#simulatore = null;
      if (c.aperto() === this.id) queueMicrotask(() => this.mostra());
    });
  }
  mostra(): void {
    const k = this.#chiaveModelli();
    if (k && (k !== this.#modelli || !this.#contratti.length)) void this.#apri(k);
    else this.#disegna();
  }
  #chiaveModelli(): string {
    return [...this.c.scena.modelli.keys()].join();
  }
  #versioni(): string[] {
    return [...this.c.scena.modelli.keys()];
  }

  // ---- dati -------------------------------------------------------------------------------------------
  async #apri(chiave: string): Promise<void> {
    this.#modelli = chiave;
    const giro = ++this.#giro;
    this.#errore = "";
    this.#lavora = true;
    this.#disegna();
    try {
      const { contratti } = await api.contratti(this.#versioni());
      if (giro !== this.#giro) return;
      this.#contratti = contratti;
      const ricordato = Number(sessionStorage.getItem(MEMORIA)) || null;
      const del = contratti.filter((x) => x.del_modello);
      const c = contratti.find((x) => x.id === (this.#contratto ?? ricordato)) ?? (del.length === 1 ? del[0] : contratti.length === 1 ? contratti[0] : null);
      this.#contratto = c?.id ?? null;
      this.#dati = this.#contratto === null ? null : await api.leggi(this.#contratto, this.#versioni());
      if (giro !== this.#giro) return;
      this.#ricevi();
    } catch (e) {
      if (giro === this.#giro) this.#errore = messaggioErrore(e);
    }
    if (giro !== this.#giro) return;
    this.#lavora = false;
    this.#disegna();
  }
  async #cambiaContratto(id: number | null): Promise<void> {
    if (this.#accesa) this.spegni();
    this.#contratto = id;
    this.#aperta = null;
    this.#dati = this.#simulatore = null;
    try {
      if (id) sessionStorage.setItem(MEMORIA, String(id));
      else sessionStorage.removeItem(MEMORIA);
    } catch { /* si va avanti senza ricordarlo */ }
    if (id) await this.#fai(() => api.leggi(id, this.#versioni()));
    else this.#disegna();
  }
  #ricevi(): void {
    const suo = this.#contratti.find((x) => x.id === this.#contratto);
    if (suo && this.#dati) suo.simulazione = this.#dati.collegamenti.length + this.#dati.persi.length > 0;
    this.#simulatore = this.#dati && new Simulatore(this.#dati, this.c.scena.modelli.values());
    const p = this.#dati && periodo(this.#dati);
    if (this.#accesa && !p) this.spegni();
    else if (p) {
      this.barra.periodo(p.dal, p.al, this.#dati!.oggi);
      if (this.#accesa) void this.#mostra(this.barra.giorno);
    }
  }
  /** Una chiamata che risponde con la simulazione aggiornata; true se è riuscita. Con un 409 si ricarica: i dati a video sono vecchi. */
  async #fai(f: () => Promise<Simulazione>, fatto = ""): Promise<boolean> {
    const giro = ++this.#giro;
    this.#lavora = true;
    this.#errore = "";
    this.#disegnaStato();
    try {
      const d = await f();
      if (giro !== this.#giro) return false;
      this.#dati = d;
      this.#ricevi();
      if (fatto) avviso(fatto);
      return true;
    } catch (e) {
      if (giro !== this.#giro) return false;
      if ((e as { stato?: number }).stato === 409 && this.#dati && this.#contratto) {
        avviso(messaggioErrore(e), "errore");
        this.#dati = await api.leggi(this.#contratto, this.#versioni()).catch(() => this.#dati);
        this.#ricevi();
      } else if (this.#dati) avviso(messaggioErrore(e), "errore");
      else this.#errore = messaggioErrore(e);
      return false;
    } finally {
      if (giro === this.#giro) {
        this.#lavora = false;
        this.#disegna();
      }
    }
  }
  #collega(id: string, x: { tipo?: TipoAttivita; elementi?: CambioElementi[] }, fatto: string): Promise<boolean> {
    return this.#fai(() => api.collega(this.#contratto!, this.#dati!.versione, this.#versioni(), [{ attivita_id: id, ...x }]), fatto);
  }

  // ---- simulazione ------------------------------------------------------------------------------------
  async #mostra(giorno: string): Promise<void> {
    if (!this.#simulatore) return;
    if (!this.#accesa) {
      this.#prima = this.c.scena.colorazioneScelta;
      this.#accesa = true;
      this.barra.elemento.hidden = false;
    }
    const f = this.#simulatore.fotogramma(giorno, { trasparenti: this.#trasparenti, confronto: this.#confronto });
    if (this.c.scena.colorazione !== f.colorazione) this.c.scena.colora(f.colorazione);
    const e = this.#dati!.economia;
    const sal = salAllaData(e, giorno);
    this.barra.importi(!e ? null : [["Previsto", euro(previstoEuro(e, giorno))], ["SAL registrati", sal ? `${euro(sal.importo)} (n. ${sal.numero} del ${dataIt(sal.data)})` : "nessuno"]]);
    this.#disegnaData(f);
    this.#disegnaScelta();
    await this.c.scena.applica();
  }
  /** Torna ai colori di prima. */
  spegni(): void {
    if (!this.#accesa) return;
    const prima = this.#prima;
    this.#chiudi();
    if (this.c.scena.colorazioneScelta?.origine === ORIGINE) this.c.scena.colora(prima?.origine === ORIGINE ? null : prima);
  }
  #chiudi(): void {
    this.barra.ferma();
    this.barra.elemento.hidden = true;
    this.#accesa = false;
    this.#prima = null;
    this.#disegna();
  }

  // ---- disegno ----------------------------------------------------------------------------------------
  #disegna(): void {
    this.#disegnaTesta();
    this.#disegnaStato();
    this.#disegnaData(this.#accesa ? this.#simulatore!.fotogramma(this.barra.giorno, { trasparenti: this.#trasparenti, confronto: this.#confronto }) : null);
    this.#disegnaAttivita();
    this.#disegnaScelta();
  }
  #disegnaTesta(): void {
    if (!this.c.scena.modelli.size) return sostituisci(this.#testa, h("p", { class: "vuoto" }, "Apri prima un modello."));
    const s = h("select", { onchange: () => void this.#cambiaContratto(Number(s.value) || null) }, h("option", { value: "" }, "Scegli il contratto…"),
      this.#contratti.map((x) => h("option", { value: x.id }, `${[x.codice, x.titolo].filter(Boolean).join(" – ") || `Contratto ${x.id}`}${x.simulazione ? "" : x.cronoprogramma ? " (da collegare)" : " (senza cronoprogramma)"}`)));
    s.value = this.#contratto === null ? "" : String(this.#contratto);
    sostituisci(this.#testa, campo("Contratto dei lavori", s));
  }
  #disegnaStato(): void {
    const d = this.#dati;
    const usa = !!d?.permessi.collega && this.c.puoScrivere();
    if (this.#lavora) return sostituisci(this.#stato, h("p", { class: "nota" }, "Leggo la simulazione…"), h("progress", { "aria-label": "Leggo la simulazione" }));
    if (this.#errore) {
      return sostituisci(this.#stato, h("p", { class: "errore-riga", role: "alert" }, h("span", null, this.#errore),
        pulsante({ testo: "Riprova", tipo: "testo", su: () => void this.#apri(this.#chiaveModelli()) })));
    }
    if (!d) {
      return sostituisci(this.#stato, this.c.scena.modelli.size > 0 && h("p", { class: "vuoto" }, this.#contratti.length
        ? "Scegli il contratto: le attività del suo cronoprogramma si legano agli elementi del modello, poi si fanno scorrere le date."
        : "Nessun contratto da simulare. Serve un cronoprogramma vigente: si prepara in Procedimento → Esecuzione → Cronoprogramma."));
    }
    const libere = d.attivita.filter((a) => !a.gruppo && !d.collegamenti.some((c) => c.attivita_id === a.id));
    sostituisci(this.#stato,
      !d.cronoprogramma && h("p", { class: "avviso-riga" }, "Il contratto non ha un cronoprogramma vigente: preparalo in Procedimento → Esecuzione → Cronoprogramma, poi torna qui."),
      d.cronoprogramma && !d.dal && h("p", { class: "avviso-riga" }, "Nessuna attività del cronoprogramma ha le date: scrivi le durate."),
      d.da_confermare > 0 && h("div", { class: "avviso-riga" }, h("p", null, `Il cronoprogramma è cambiato: ${plurale(d.da_confermare, "attività ritrovata", "attività ritrovate")} dal codice o dal nome.`),
        usa && h("div", { class: "azioni" }, pulsante({ testo: "Vanno bene", tipo: "tonale", titolo: "Conferma le attività ritrovate; quelle segnate «da controllare» guardale prima",
          su: () => void this.#fai(() => api.riallinea(this.#contratto!, d.versione, this.#versioni()), "Attività confermate.") }))),
      d.persi.length > 0 && h("details", { open: true }, h("summary", null, `${plurale(d.persi.length, "collegamento perso", "collegamenti persi")}: l'attività non c'è più`),
        h("ul", { class: "elenco" }, d.persi.map((p) => {
          const s = h("select", { "aria-label": `Nuova attività per ${nomeAttivita(p)}` }, h("option", { value: "" }, "Passa a…"), libere.map((a) => h("option", { value: a.id }, nomeAttivita(a))));
          s.addEventListener("change", () => { if (s.value) void this.#fai(() => api.sposta(this.#contratto!, p.id, d.versione, this.#versioni(), s.value), "Elementi passati all'altra attività."); });
          const che = [p.scelti && plurale(p.scelti, "elemento scelto", "elementi scelti"), p.regole && plurale(p.regole, "regola", "regole")].filter(Boolean).join(", ");
          return h("li", { class: "sim-perso" }, h("div", null, h("strong", null, nomeAttivita(p)), h("p", { class: "nota" }, `${p.motivo}. ${che || "Solo il tipo"}: ${TIPI[p.tipo].toLowerCase()}.`),
            usa && h("div", { class: "azioni" }, s, pulsante({ icona: "cestino", titolo: `Elimina il collegamento di ${nomeAttivita(p)}`,
              su: () => conferma("Elimina il collegamento", `Tolgo gli elementi scelti per «${nomeAttivita(p)}»?`, "Elimina",
                () => void this.#fai(() => api.togli(this.#contratto!, p.id, d.versione, this.#versioni()), "Collegamento eliminato.")) }))));
        }))));
  }
  #disegnaData(f: Fotogramma | null): void {
    const d = this.#dati;
    if (!d?.dal || this.#errore) return sostituisci(this.#data);
    if (!f) {
      return sostituisci(this.#data, h("div", { class: "azioni" },
        pulsante({ testo: "Avvia la simulazione", icona: "riproduci", tipo: "pieno", su: () => void this.#mostra(this.barra.giorno) }),
        h("span", { class: "nota" }, `Lavori dal ${dataIt(d.dal)} al ${dataIt(d.al)}`)));
    }
    const g = this.barra.giorno;
    const voce = (nome: string, colore: string | null, s: Insieme | undefined, visibile: boolean, nota = "") => {
      const n = quanti(s ?? new Map());
      return n > 0 && h("li", null, h("button", { type: "button", disabled: !visibile, title: visibile ? `Scegli «${nome}»` : "Adesso non si vedono", onclick: () => this.c.scena.seleziona(new Map(s)) },
        h("span", { class: `tinta ${colore ? "" : "sim-naturale"}`, style: colore ? `background:${colore}` : "" }), h("span", { class: "legenda-nome" }, nome, nota && h("span", { class: "nota" }, ` ${nota}`)), h("span", { class: "conta" }, numero(n))));
    };
    const stati = (Object.keys(ASPETTO) as Stato[]).map((k) => voce(ASPETTO[k].nome, this.#confronto && ["in_corso", "in_demolizione", "in_uso"].includes(k) ? null : ASPETTO[k].colore, f.stati.get(k),
      k !== "tolto" && (k !== "non_iniziato" || this.#trasparenti), k === "tolto" ? "(nascosti)" : k === "non_iniziato" ? (this.#trasparenti ? "(trasparenti)" : "(nascosti)") : k === "senza_attivita" ? "(sempre visibili)" : ""));
    const corso = d.attivita.filter((a) => !a.gruppo && statoAttivita(a, g) === "in_corso");
    const conAvanzamento = d.permessi.cronoprogramma;
    const futuro = g > d.oggi;
    sostituisci(this.#data,
      h("h3", null, `Il ${dataIt(g)}`),
      h("ul", { class: "legenda", "aria-label": "Elementi per stato" }, stati),
      this.#confronto && (f.esiti.size ? h("ul", { class: "legenda", "aria-label": "Elementi per confronto" }, (Object.keys(CONFRONTO) as EsitoConfronto[]).map((k) => voce(CONFRONTO[k].nome, CONFRONTO[k].colore, f.esiti.get(k), true)))
        : h("p", { class: "nota" }, futuro ? "La data è futura: l'avanzamento di quel giorno non si conosce, il confronto non c'è." : "Nessun elemento ha un'attività da confrontare.")),
      h("div", { class: "azioni" }, interruttore("Trasparenti prima dell'inizio", this.#trasparenti, (v) => { this.#trasparenti = v; void this.#mostra(this.barra.giorno); }),
        conAvanzamento && interruttore("Confronta con l'avanzamento", this.#confronto, (v) => { this.#confronto = v; void this.#mostra(this.barra.giorno); })),
      h("h3", null, corso.length ? plurale(corso.length, "attività in corso", "attività in corso") : "Nessuna attività in corso"),
      corso.length > 0 && h("div", { class: "scorri" }, h("table", { class: "tabella" },
        h("thead", null, h("tr", null, h("th", null, "Attività"), h("th", { class: "num" }, "Tempo"), conAvanzamento && h("th", { class: "num" }, "Fatto"))),
        h("tbody", null, corso.slice(0, MOSTRATE).map((a) => {
          const e = confronto(a, g, d.oggi);
          return h("tr", null, h("td", { title: nomeAttivita(a) }, nomeAttivita(a)), h("td", { class: "num" }, percento(previsto(a, g))),
            conAvanzamento && h("td", { class: `num ${e === "indietro" ? "avvertenza" : ""}`, title: e ? CONFRONTO[e].nome : "" }, percento(Number(a.avanzamento))));
        })))),
      conAvanzamento && h("p", { class: "nota" }, `«Tempo» è la parte di durata trascorsa, «Fatto» l'avanzamento registrato adesso nel cronoprogramma${g === d.oggi ? "" : `, non quello del ${dataIt(g)}`}. `
        + "L'avanzamento è dell'attività intera, non del singolo elemento."),
      ...(d.economia?.avvisi ?? []).map((x) => h("p", { class: "nota" }, x)),
      this.c.puoScrivere() && h("div", { class: "azioni" }, pulsante({ testo: "Immagine", icona: "foto", tipo: "contorno", titolo: "Scarica l'immagine del modello a questa data", su: () => void this.#immagine() }),
        ...(["attivita", "elementi"] as const).map((k) => {
          const s = h("select", { "aria-label": k === "attivita" ? "Scarica la tabella delle attività" : "Scarica l'elenco degli elementi" },
            h("option", { value: "" }, k === "attivita" ? "Scarica le attività…" : "Scarica gli elementi…"), [["xlsx", "Excel"], ["ods", "LibreOffice"], ["csv", "CSV"]].map(([v, t]) => h("option", { value: v }, t)));
          s.addEventListener("change", () => {
            const formato = s.value;
            s.value = "";
            void api.tabella(this.#contratto!, this.#versioni(), this.barra.giorno, k === "elementi", formato).then((x) => scaricaFile(x.nome, x.dati))
              .catch((e) => avviso(`Tabella non scaricata: ${messaggioErrore(e)}`, "errore"));
          });
          return s;
        })));
  }
  #disegnaScelta(): void {
    const s = this.c.scena.selezione;
    const n = quanti(s);
    this.elemento.querySelectorAll<HTMLButtonElement>("[data-scelta]").forEach((b) => {
      b.disabled = !n || this.#lavora;
      b.querySelector("span")!.textContent = b.dataset.scelta === "aggiungi" ? `Aggiungi la scelta (${numero(n)})` : `Togli la scelta (${numero(n)})`;
    });
    let testo = "";
    if (n === 1 && this.#simulatore) {
      for (const [m, x] of s) for (const i of x) {
        const e = this.#simulatore.elemento(m, i, this.barra.giorno);
        if (e) testo = `Elemento scelto: ${e.attivita.length ? e.attivita.map(nomeAttivita).join(", ") : "nessuna attività"}${this.#accesa ? ` – ${ASPETTO[e.stato].nome.toLowerCase()}` : ""}`;
      }
    }
    sostituisci(this.#scelta, testo && h("p", { class: "avviso-riga" }, testo));
  }

  // ---- attività ---------------------------------------------------------------------------------------
  #disegnaAttivita(): void {
    const d = this.#dati;
    if (!d || !this.#simulatore || this.#errore || !d.attivita.length) return sostituisci(this.#attivita);
    const usa = d.permessi.collega && this.c.puoScrivere();
    const senza = this.#simulatore.senzaElementi();
    const fuori = this.#simulatore.fotogramma(this.barra.giorno || d.dal || d.oggi, { trasparenti: false, confronto: false }).stati.get("senza_attivita");
    const foglie = d.attivita.filter((a) => !a.gruppo);
    const elenco = h("ul", { class: "elenco sim-attivita" });
    const riempi = () => {
      const q = this.#cerca.trim().toLowerCase();
      const trovate = q ? foglie.filter((a) => nomeAttivita(a).toLowerCase().includes(q)) : foglie;
      sostituisci(elenco, trovate.slice(0, MOSTRATE).map((a) => this.#riga(a, usa)),
        trovate.length > MOSTRATE && h("li", null, h("span", { class: "nota" }, `Altre ${numero(trovate.length - MOSTRATE)}: scrivi una parte del nome.`)),
        !trovate.length && h("li", null, h("span", { class: "nota" }, "Nessuna attività con questo nome.")));
      this.#disegnaScelta();
    };
    const cerca = h("input", { type: "search", value: this.#cerca, placeholder: "Cerca un'attività", "aria-label": "Cerca un'attività", oninput: () => { this.#cerca = cerca.value; riempi(); } });
    sostituisci(this.#attivita, this.#scelta,
      h("details", { open: true }, h("summary", null, `Attività (${numero(foglie.length)})`), h("div", { class: "pila" },
        usa && h("p", { class: "nota" }, "Apri un'attività e dalle i suoi elementi: scegliendoli nel modello, con una regola, o tutti insieme dal computo."),
        usa && d.permessi.importi && h("div", { class: "azioni" }, pulsante({ testo: "Proponi dal computo", icona: "copia_oggetti", tipo: "tonale", su: () => this.#dalComputo() })),
        foglie.length > 12 && cerca, elenco)),
      quanti(fuori ?? new Map()) > 0 && h("div", { class: "azioni" }, h("span", null, `Elementi senza attività: ${numero(quanti(fuori!))}`),
        pulsante({ testo: "Scegli", tipo: "testo", titolo: "Sceglie nel modello gli elementi senza attività", su: () => this.c.scena.seleziona(new Map(fuori)) })),
      d.permessi.cronoprogramma ? senza.length > 0 && h("details", null, h("summary", null, `Attività senza elementi: ${numero(senza.length)}`),
        h("ul", { class: "elenco" }, senza.slice(0, MOSTRATE).map(({ attivita: a, altrove }) => h("li", null, h("button", { type: "button", class: "voce", onclick: () => this.#apriRiga(a.id) }, nomeAttivita(a),
          altrove.length > 0 && h("span", { class: "nota" }, `Ha elementi in un modello non aperto: ${altrove.join(", ")}`))))),
        senza.length > MOSTRATE && h("p", { class: "nota" }, `Prime ${MOSTRATE}: la tabella scaricata le ha tutte.`))
        : d.attivita_non_collegate > 0 && h("p", { class: "nota" }, `Altre ${numero(d.attivita_non_collegate)} attività del cronoprogramma non sono collegate.`));
    riempi();
  }
  #apriRiga(id: string): void {
    this.#aperta = id;
    this.#cerca = "";
    const a = this.#dati!.attivita.find((x) => x.id === id);
    if (a && this.#dati!.attivita.length > MOSTRATE) this.#cerca = nomeAttivita(a);
    this.#disegnaAttivita();
    this.elemento.querySelector(`[data-attivita="${CSS.escape(id)}"]`)?.scrollIntoView({ block: "center" });
  }
  #riga(a: Attivita, usa: boolean): HTMLElement {
    const c = this.#dati!.collegamenti.find((x) => x.attivita_id === a.id);
    const n = this.#simulatore!.quanti.get(a.id) ?? 0;
    const aperta = this.#aperta === a.id;
    const testa = h("button", { type: "button", class: "voce", "aria-expanded": aperta, onclick: () => { this.#aperta = aperta ? null : a.id; this.#disegnaAttivita(); } },
      h("span", null, nomeAttivita(a)),
      h("span", { class: "nota" }, `${a.inizio && a.fine ? `${dataIt(a.inizio)} – ${dataIt(a.fine)}` : "senza date"} · ${c ? TIPI[c.tipo].toLowerCase() : "da collegare"}${c?.tipo === "solo_tempo" ? "" : ` · ${plurale(n, "elemento", "elementi")}`}`),
      c?.da_controllare && h("span", { class: "nota avvertenza" }, c.da_controllare));
    return h("li", { "data-attivita": a.id, class: aperta ? "sim-aperta" : "" }, h("div", null, testa, aperta && this.#dettaglio(a, c, n, usa)));
  }
  #dettaglio(a: Attivita, c: Collegamento | undefined, n: number, usa: boolean): HTMLElement {
    const elementi = (): Insieme => this.c.scena.daRiferimenti((c?.modelli ?? []).flatMap((m) => [...m.da_regola, ...m.a_mano].map((guid) => ({ versione: m.versione, guid }))));
    const persi = (c?.modelli ?? []).filter((m) => m.n_persi);
    const errori = (c?.modelli ?? []).filter((m) => m.errore);
    const tipo = c?.tipo ?? "costruzione";
    const bottone = (che: "aggiungi" | "togli") => {
      const b = pulsante({ testo: "…", tipo: che === "aggiungi" ? "tonale" : "contorno", su: () => void this.#conLaScelta(a, che) });
      b.dataset.scelta = che;
      return b;
    };
    return h("div", { class: "pila sim-dettaglio" },
      usa && campo("Che cosa fa", scelta((Object.keys(TIPI) as TipoAttivita[]).map((k) => ({ valore: k, testo: TIPI[k] })), tipo,
        (v) => void this.#collega(a.id, { tipo: v }, "Tipo cambiato.")),
      tipo === "demolizione" ? "Gli elementi ci sono già e alla fine spariscono." : tipo === "provvisorio" ? "Gli elementi compaiono all'inizio e spariscono alla fine."
        : tipo === "solo_tempo" ? "Non ha elementi: conta solo per le date." : "Gli elementi compaiono all'inizio e restano."),
      tipo !== "solo_tempo" && n > 0 && h("div", { class: "azioni" }, pulsante({ testo: "Mostra gli elementi", tipo: "testo", su: () => { const s = elementi(); this.c.scena.seleziona(s); void this.c.inquadra(s); } })),
      ...errori.map((m) => h("p", { class: "errore-riga" }, `La regola non si può leggere: ${m.errore}`)),
      persi.length > 0 && h("details", { open: true }, h("summary", null, `${plurale(persi.reduce((k, m) => k + m.n_persi, 0), "elemento scelto non è", "elementi scelti non sono")} più nel modello`),
        h("ul", null, persi.flatMap((m) => m.persi).slice(0, 50).map((p) => h("li", { class: "nota" }, p.nome || p.guid))),
        usa && h("div", { class: "azioni" }, pulsante({ testo: "Togli i persi", tipo: "contorno", su: () => void this.#collega(a.id, { elementi: persi.map((m) => ({ versione: m.versione, togli_persi: true })) }, "Elementi persi tolti.") }))),
      usa && tipo !== "solo_tempo" && h("div", { class: "azioni" }, bottone("aggiungi"), c && bottone("togli")),
      usa && tipo !== "solo_tempo" && new EditorRegola(this.c, c?.modelli ?? [], (cambi, fatto) => void this.#collega(a.id, { elementi: cambi }, fatto)).elemento);
  }
  async #conLaScelta(a: Attivita, che: "aggiungi" | "togli"): Promise<void> {
    let senzaGuid = 0;
    const elementi: CambioElementi[] = [];
    for (const [id, x] of this.c.scena.selezione) {
      const m = this.c.scena.modelli.get(id)!;
      const guid = [...x].flatMap((i) => m.elementi[i].guid || (senzaGuid++, []));
      if (guid.length) elementi.push(che === "aggiungi" ? { versione: id, aggiungi: guid } : { versione: id, togli: guid });
    }
    if (senzaGuid) avviso(`${plurale(senzaGuid, "elemento non ha", "elementi non hanno")} un GUID nel modello: non si possono collegare.`, "errore");
    if (!elementi.length) return;
    const c = this.#dati!.collegamenti.find((x) => x.attivita_id === a.id);
    const dalla = che === "togli" ? elementi.reduce((n, e) => {
      const r = new Set(c?.modelli.find((m) => m.versione === e.versione)?.da_regola);
      return n + e.togli!.filter((g) => r.has(g)).length;
    }, 0) : 0;
    if (await this.#collega(a.id, { elementi }, dalla ? "" : che === "aggiungi" ? "Elementi aggiunti." : "Elementi tolti.") && dalla) {
      avviso(`${plurale(dalla, "elemento viene", "elementi vengono")} dalla regola: per toglierli cambia i suoi filtri.`);
    }
  }
  #dalComputo(): void {
    const d = this.#dati!;
    chiediDalComputo({ contratto: this.#contratto!, versioni: this.#versioni(), attivita: d.attivita.filter((a) => !a.gruppo),
      collegate: new Set(d.collegamenti.filter((c) => c.tipo !== "solo_tempo" && c.modelli.length).map((c) => c.attivita_id)),
      applica: (voci) => this.#fai(() => api.collega(this.#contratto!, d.versione, this.#versioni(), voci), "Elementi collegati dal computo.") });
  }
  async #immagine(): Promise<void> {
    const d = this.#dati!;
    const g = this.barra.giorno;
    try {
      const f = this.#simulatore!.fotogramma(g, { trasparenti: this.#trasparenti, confronto: this.#confronto });
      await this.c.scena.applica();
      const legenda = [...f.colorazione.voci.filter((v) => v.opacita !== 0).map((v) => ({ nome: `${v.etichetta} (${numero(v.quanti)})`, colore: v.colore })),
        ...(["presente", "esistente"] as const).flatMap((k) => (conta(f.stati, k) ? [{ nome: `${ASPETTO[k].nome} (${numero(conta(f.stati, k))})`, colore: null }] : []))];
      const contratto = [d.contratto.codice, d.contratto.titolo].filter(Boolean).join(" – ");
      const b = await immagineAllaData(await this.c.motore.immagine(), `Lavori al ${dataIt(g)}`, contratto, legenda,
        [d.cronoprogramma ? `Cronoprogramma n. ${d.cronoprogramma.numero}` : "", [...this.c.scena.modelli.values()].map((m) => m.titolo).join(", "),
          this.#confronto ? "L'avanzamento è dell'attività, non del singolo elemento" : ""].filter(Boolean).join(" · "));
      scaricaFile(`${nomeFile(`simulazione_${d.contratto.codice ?? d.contratto.id}_${g}`)}.png`, b);
    } catch (e) {
      avviso(`Immagine non creata: ${messaggioErrore(e)}`, "errore");
    }
  }
}
