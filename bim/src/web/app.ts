import { Motore, Vector3 } from "./adattatore/motore";
import { Dintorni } from "./adattatore/dintorni";
import { Sezioni } from "./adattatore/sezioni";
import { Misure } from "./adattatore/misure";
import { Ids } from "./adattatore/ids";
import { calcola, libera } from "./adattatore/finestre";
import { Piante } from "./adattatore/piante";
import { creaViewpoint, ripristinaViewpoint } from "./adattatore/bcf";
import { api } from "./api";
import { nomeClasse, nomeIfc, SPENTE_ALL_APERTURA, chiaveClasse } from "./dati/classi_it";
import { coloraPer } from "./dati/colori";
import { calcolaLente, controllaDati, leggiLente, preparaLente } from "./dati/lenti";
import { aggiungi, type Insieme, Modello, quanti, vuoto } from "./dati/modello";
import { genera } from "./dati/genera";
import { type Colorazione, COPPIA, type LenteAttiva, Scena } from "./dati/scena";
import { eseguiStampa } from "./dati/stampa";
import { apriFinestra, dentroApp, inFinestra, invia } from "./messaggi";
import { PannelloCarta } from "./pannelli/carta";
import { PannelloClassi } from "./pannelli/classi";
import { PannelloColora } from "./pannelli/colora";
import type { Contesto, Pannello, StatoCaricamento } from "./pannelli/contesto";
import { PannelloDintorni } from "./pannelli/dintorni";
import { PannelloEsplora } from "./pannelli/esplora";
import { PannelloGuide, segnalaGuida } from "./pannelli/guide";
import { PannelloLenti } from "./pannelli/lenti";
import { PannelloMisure } from "./pannelli/misure";
import { PannelloModelli } from "./pannelli/modelli";
import { PannelloNuvole } from "./pannelli/nuvole";
import { PannelloPianteDxf } from "./pannelli/piante_dxf";
import { PannelloProprieta } from "./pannelli/proprieta";
import { PannelloSezioni } from "./pannelli/sezioni";
import { PannelloSimulazione } from "./pannelli/simulazione";
import { PannelloStruttura } from "./pannelli/struttura";
import { PannelloTavole } from "./pannelli/tavole";
import { PannelloVerifica } from "./pannelli/verifica";
import { PannelloViste } from "./pannelli/viste";
import type { DatiVista, ElementoIndice, MessaggioIn, Modo, Permesso, Tema, VersioneAperta, ViewpointBcf } from "./tipi";
import { avviso, finestra, premi, pulsante } from "./ui/comuni";
import { h, messaggioErrore, plurale, ritarda, sostituisci } from "./ui/dom";
import { icona } from "./ui/icone";

/** Le voci della barra: diciassette pannelli in nove gruppi. Dentro un gruppo si passa da uno all'altro con le linguette in cima al pannello. */
const GRUPPI: { id: string; testo: string; icona: string; titolo: string; voci: { id: string; testo: string; titolo: string }[] }[] = [
  { id: "elementi", testo: "Elementi", icona: "classi", titolo: "Che cosa c'è nel modello: classi, piani, ricerca, modelli aperti", voci: [
    { id: "classi", testo: "Classi", titolo: "Accendi e spegni i tipi di elemento (muri, porte, tubi…)" },
    { id: "struttura", testo: "Struttura", titolo: "Piani e locali" },
    { id: "esplora", testo: "Esplora", titolo: "Cerca elementi per proprietà" },
    { id: "modelli", testo: "Modelli", titolo: "Modelli aperti" }] },
  { id: "vista", testo: "Viste e sezioni", icona: "sezioni", titolo: "Da dove si guarda e che cosa si taglia", voci: [
    { id: "viste", testo: "Viste", titolo: "Viste standard e salvate" },
    { id: "sezioni", testo: "Sezioni", titolo: "Piani di taglio" },
    { id: "dintorni", testo: "Contesto", titolo: "Dintorni 3D della sede" }] },
  { id: "colori", testo: "Colori", icona: "colora", titolo: "Colorare gli elementi", voci: [
    { id: "lenti", testo: "Lenti", titolo: "Regole di colore salvate e condivise" },
    { id: "colora", testo: "Colora", titolo: "Un colore per ogni valore di una proprietà, al volo" }] },
  { id: "misure", testo: "Misure", icona: "misure", titolo: "Lunghezze, aree, angoli e volumi", voci: [{ id: "misure", testo: "Misure", titolo: "" }] },
  { id: "disegni", testo: "Disegni", icona: "tavole", titolo: "Piante, prospetti e fogli da stampare", voci: [
    { id: "tavole", testo: "Piante e DXF", titolo: "Una pianta o un prospetto alla volta, anche in DXF" },
    { id: "carta", testo: "Spazio carta", titolo: "Fogli con finestre in scala, cartiglio e stampa in PDF" }] },
  { id: "rilievi", testo: "Rilievi", icona: "nuvole", titolo: "Nuvole di punti e piante DXF insieme al modello", voci: [
    { id: "nuvole", testo: "Rilievi", titolo: "Nuvole di punti" },
    { id: "piante", testo: "DXF sotto il modello", titolo: "Piante DXF alla quota del loro piano" }] },
  { id: "verifica", testo: "Verifica", icona: "verifica", titolo: "IDS, interferenze e confronti", voci: [{ id: "verifica", testo: "Verifica", titolo: "" }] },
  { id: "simulazione", testo: "Simulazione", icona: "storia", titolo: "I lavori nel tempo: il modello alla data scelta, dal cronoprogramma", voci: [{ id: "simulazione", testo: "Simulazione", titolo: "" }] },
  { id: "guide", testo: "Guide", icona: "aiuto", titolo: "Percorsi guidati, un passo alla volta", voci: [{ id: "guide", testo: "Guide", titolo: "" }] },
];
const gruppoDi = (voce: string) => GRUPPI.find((g) => g.voci.some((v) => v.id === voce));
const MODI: Record<Modo, string> = { visualizzatore: "classi", esplora: "esplora", verifica: "verifica", tavole: "tavole", carta: "carta" };
const stretto = () => innerWidth < 760;
/** larghezze dei pannelli, come nel foglio di stile */
const LARGHEZZA = { sinistra: 340, largo: 560, destra: 320 };

export class App implements Contesto {
  readonly motore: Motore;
  readonly scena: Scena;
  readonly sezioni: Sezioni;
  readonly misure: Misure;
  readonly ids: Ids;
  readonly piante: Piante;
  readonly dintorni: Dintorni;
  versioni: VersioneAperta[] = [];
  permesso: Permesso = "mostra";
  sede: string | number | null = null;
  #sedeNome = "";
  #tema: Tema = "chiaro";

  #caricamenti = new Map<string, StatoCaricamento>();
  #stop: AbortController | null = null;
  #coda: Promise<void> = Promise.resolve();
  #giro = 0;
  /** richieste arrivate prima che i modelli siano pronti */
  #dopo: (() => void)[] = [];
  #pronto = true;

  #palco = h("main", { class: "palco", "aria-label": "Modello 3D" });
  #tela = h("div", { class: "tela", "data-guida": "modello", tabindex: "0", role: "application", "aria-label": "Modello 3D. Frecce del mouse per girare, F inquadra, Esc annulla." });
  #sinistra = h("aside", { class: "pannello sinistra", hidden: true });
  #destra = h("aside", { class: "pannello destra", hidden: true, "aria-label": "Proprietà" });
  #barra = h("nav", { class: "barra", "aria-label": "Strumenti del visualizzatore" });
  #selezione = h("div", { class: "selezione", hidden: true, role: "toolbar", "aria-label": "Elementi scelti" });
  #stato = h("div", { class: "pillole" });
  #fonti = h("div", { class: "fonti-contesto", hidden: true });
  #carico = h("div", { class: "carico", hidden: true, role: "status" });
  /** i pulsanti della barra, per gruppo, e il pannello di ogni gruppo aperto per ultimo */
  #bottoni = new Map<string, HTMLButtonElement>();
  #ultima = new Map<string, string>();
  #pannelli = new Map<string, Pannello>();
  #aperto: Pannello | null = null;
  #proprietaChiusa = false;
  #chiaveStato = "";
  /** true mentre si esegue un comando dell'app: le proprietà non si aprono da sole */
  #comandoApp = false;
  /** aperto per vedere un rilievo, senza modelli */
  #soloNuvole = false;
  #bProiezione: HTMLButtonElement;
  #bPersona: HTMLButtonElement;
  #bProprieta: HTMLButtonElement;
  #classi: PannelloClassi;
  #proprieta: PannelloProprieta;
  #tavole: PannelloTavole;
  #carta: PannelloCarta;
  #verifica: PannelloVerifica;
  #sezioniPannello: PannelloSezioni;
  #lenti: PannelloLenti;
  #nuvole: PannelloNuvole;
  #piante: PannelloPianteDxf;

  constructor(radice: HTMLElement) {
    this.#palco.append(this.#tela, this.#stato, this.#selezione, this.#fonti, this.#carico);
    const corpo = h("div", { class: "corpo" }, this.#sinistra, this.#palco, this.#destra);
    radice.append(this.#barra, corpo);

    this.motore = new Motore(this.#tela);
    this.scena = new Scena(this.motore);
    const visibili = (id: string) => this.scena.idVisibili(id);
    this.sezioni = new Sezioni(this.motore, visibili);
    this.misure = new Misure(this.motore);
    this.ids = new Ids(this.motore);
    this.piante = new Piante(this.motore, visibili);

    this.dintorni = new Dintorni(this.motore, () => [...this.scena.modelli.values()], () => this.versioni.filter((v) => this.scena.modelli.has(v.id)));
    const dintorni = new PannelloDintorni(this);
    this.dintorni.suCambio = () => {
      dintorni.disegna();
      const a = this.dintorni.attribuzioni();
      this.#fonti.hidden = !a.length;
      this.#fonti.textContent = a.join(" · ");
      this.#fonti.title = this.#fonti.textContent;
    };

    this.#classi = new PannelloClassi(this);
    this.#proprieta = new PannelloProprieta(this, (m, i) => {
      this.apri("classi");
      this.#classi.mostraElemento(m, i);
    });
    this.#carta = new PannelloCarta(this);
    this.#tavole = new PannelloTavole(this, (s, o) => { this.apri("carta"); this.#carta.daTavole(s, o); });
    this.#palco.append(this.#tavole.foglio, this.#carta.foglioElemento);
    this.#verifica = new PannelloVerifica(this);
    this.#sezioniPannello = new PannelloSezioni(this);
    this.#lenti = new PannelloLenti(this);
    this.#nuvole = new PannelloNuvole(this);
    this.#piante = new PannelloPianteDxf(this);
    const simulazione = new PannelloSimulazione(this);
    this.#palco.append(simulazione.barra.elemento);
    for (const p of [
      this.#classi, new PannelloModelli(this),
      new PannelloStruttura(this, (m, i) => { this.apri("tavole"); void this.#tavole.apriPiano(m, i); }),
      this.#sezioniPannello, new PannelloMisure(this), new PannelloViste(this), dintorni, new PannelloColora(this), this.#tavole,
      new PannelloEsplora(this), this.#verifica, this.#lenti, this.#carta, this.#nuvole, this.#piante, simulazione,
      new PannelloGuide(this),
    ]) this.#pannelli.set(p.id, p);

    this.#bProiezione = pulsante({ icona: "prospettica", titolo: "Passa alla vista ortografica", su: () => void this.#cambiaProiezione() });
    this.#bPersona = pulsante({ icona: "persona", titolo: "Cammina nel modello (W A S D)", premuto: false, su: () => void this.#cambiaPersona() });
    this.#bProprieta = pulsante({ icona: "proprieta", titolo: "Proprietà dell'elemento", premuto: false, su: () => {
      this.#proprietaChiusa = !this.#destra.hidden;
      this.#mostraProprieta(!this.#proprietaChiusa);
    } });
    this.#costruisciBarra();
    this.#costruisciDestra();
    this.#eventi();
    this.#disegnaStato();
    if (!dentroApp()) sostituisci(this.#carico, h("p", null, "Il visualizzatore si apre dalla voce BIM di AURA.")), (this.#carico.hidden = false);
  }

  aperto(): string | null {
    return this.#aperto?.id ?? null;
  }
  nuovaLente(campo: string): void {
    this.apri("lenti");
    this.#lenti.nuovaPer(campo);
  }
  puoScrivere(): boolean {
    return this.permesso === "usa";
  }
  statoCaricamento(v: string): StatoCaricamento | undefined {
    return this.#caricamenti.get(v);
  }

  aggiornaStato(): void {
    this.#disegnaStato();
  }

  // ---- interfaccia --------------------------------------------------------------------------------
  #costruisciBarra(): void {
    const sinistra = h("div", { class: "barra-voci" }, GRUPPI.map((g) => {
      const b = pulsante({ icona: g.icona, testo: g.testo, titolo: g.titolo, tipo: "testo", premuto: false, classe: "voce-barra",
        // un secondo tocco sul gruppo aperto chiude; altrimenti si torna all'ultimo pannello usato
        su: () => (gruppoDi(this.#aperto?.id ?? "") === g ? this.chiudiPannello() : this.apri(this.#ultima.get(g.id) ?? g.voci[0].id)) });
      b.dataset.voci = g.voci.map((v) => v.id).join(" ");
      this.#bottoni.set(g.id, b);
      return b;
    }));
    this.#barra.append(sinistra, h("div", { class: "barra-destra" },
      pulsante({ icona: "pieno", titolo: inFinestra ? "Schermo intero (Esc per uscire)" : "Apri a pieno schermo in una finestra a parte",
        su: () => this.#pienoSchermo() }),
      pulsante({ icona: "inquadra", titolo: "Inquadra tutto (F)", guida: "inquadra", su: () => void this.inquadra(null) }),
      this.#bProiezione, this.#bPersona, this.#bProprieta,
      pulsante({ icona: "aiuto", titolo: "Aiuto e scorciatoie", guida: "aiuto", su: () => this.#aiuto() })));
  }
  #costruisciDestra(): void {
    this.#destra.append(this.#testata("Proprietà", () => {
      this.#proprietaChiusa = true;
      this.#mostraProprieta(false);
    }), this.#proprieta.elemento);
  }
  #testata(titolo: string, chiudi: () => void): HTMLElement {
    return h("header", { class: "pannello-testa" }, h("h2", null, titolo),
      pulsante({ icona: "chiudi", titolo: `Chiudi ${titolo}`, su: chiudi }));
  }
  /** Apre un pannello; con [alterna] un secondo tocco sulla stessa voce lo chiude. */
  apri(id: string, alterna = false): void {
    if (alterna && this.#aperto?.id === id) return this.chiudiPannello();
    const p = this.#pannelli.get(id);
    if (!p || this.#aperto === p) return;
    this.#aperto?.nascondi?.();
    this.#aperto = p;
    if (!this.#insieme(!!p.largo)) this.#mostraProprieta(false);
    const g = gruppoDi(id)!;
    this.#ultima.set(g.id, id);
    sostituisci(this.#sinistra, this.#testata(g.voci.length > 1 ? g.testo : p.titolo, () => this.chiudiPannello()), g.voci.length > 1 && this.#linguette(g, id), p.elemento);
    this.#sinistra.classList.toggle("largo", !!p.largo);
    this.#sinistra.setAttribute("aria-label", p.titolo);
    this.#sinistra.hidden = false;
    for (const [k, b] of this.#bottoni) premi(b, k === g.id);
    this.#bottoni.get(g.id)?.scrollIntoView({ block: "nearest", inline: "nearest" });
    p.mostra?.();
  }
  /** Le voci di un gruppo in cima al suo pannello; frecce per spostarsi, come in ogni elenco di linguette. */
  #linguette(g: (typeof GRUPPI)[number], id: string): HTMLElement {
    const vai = (n: number) => {
      const v = g.voci[(n + g.voci.length) % g.voci.length];
      this.apri(v.id);
      this.#sinistra.querySelector<HTMLElement>(`[data-voce="${v.id}"]`)?.focus();
    };
    return h("div", { class: "schede gruppo", role: "tablist", "aria-label": g.testo }, g.voci.map((v, n) => h("button", {
      type: "button", role: "tab", title: v.titolo, "aria-selected": v.id === id, tabindex: v.id === id ? "0" : "-1", "data-voce": v.id, "data-guida": `voce-${v.id}`,
      onclick: () => this.apri(v.id), onkeydown: (e: KeyboardEvent) => {
        if (e.key === "ArrowRight" || e.key === "ArrowLeft") { e.preventDefault(); vai(n + (e.key === "ArrowRight" ? 1 : -1)); }
      } }, v.testo)));
  }
  chiudiPannello(): void {
    this.#aperto?.nascondi?.();
    const id = this.#aperto?.id;
    this.#aperto = null;
    this.#sinistra.hidden = true;
    for (const b of this.#bottoni.values()) premi(b, false);
    if (id && this.#sinistra.contains(document.activeElement)) this.#bottoni.get(gruppoDi(id)!.id)?.focus();
  }
  /** Due pannelli insieme solo se al modello resta almeno metà della larghezza (mai sotto 1100 px). */
  #insieme(largo: boolean): boolean {
    return innerWidth >= 1100 && (largo ? LARGHEZZA.largo : LARGHEZZA.sinistra) + LARGHEZZA.destra <= innerWidth / 2;
  }
  #mostraProprieta(si: boolean): void {
    if (si && this.#aperto && !this.#insieme(!!this.#aperto.largo)) this.chiudiPannello();
    if (this.#destra.hidden === si) queueMicrotask(() => this.#disegnaSelezione());
    this.#destra.hidden = !si;
    premi(this.#bProprieta, si);
  }
  tema(t: Tema): void {
    this.#tema = t;
    document.documentElement.dataset.tema = t;
    this.motore.tema(t);
    this.#piante.tema(t === "scuro");
  }

  #disegnaStato(): void {
    const s = this.scena;
    // si chiama a ogni movimento della camera: rifare i pulsanti farebbe perdere il clic di chi li sta toccando
    const chiave = JSON.stringify([!!s.isolati, quanti(s.nascosti), !!s.fuoco, s.primoPiano?.voci.map((v) => v.etichetta), s.colorazione?.lente?.titolo, s.colorazione?.origine === "bcf", s.colorazione?.altri?.opacita,
      this.motore.navigazione, this.motore.ortografica]);
    if (chiave === this.#chiaveStato) return;
    this.#chiaveStato = chiave;
    const parti: HTMLElement[] = [];
    const filtri: string[] = [];
    if (s.isolati) filtri.push("elementi isolati");
    if (!vuoto(s.nascosti)) filtri.push(plurale(quanti(s.nascosti), "nascosto", "nascosti"));
    if (s.fuoco && !s.primoPiano) filtri.push("resto in trasparenza");
    if (s.primoPiano) {
      parti.push(h("div", { class: "pillola primo-piano" },
        h("span", { class: "primo-piano-voci" }, s.primoPiano.voci.slice(0, 2).map((v) => h("span", { title: v.etichetta },
          h("i", { class: "tinta", style: `background:${v.colore}` }), v.etichetta))),
        pulsante({ testo: "Torna alla vista normale", tipo: "tonale", su: () => {
          s.vistaNormale();
          void this.inquadra(null);
        } })));
    }
    if (s.colorazione?.lente) {
      parti.push(h("div", { class: "pillola pillola-lente" }, icona("lente", 16),
        h("span", { class: "pillola-nome" }, `Lente «${s.colorazione.lente.titolo}»${s.colorazione.altri?.opacita === 0 ? " · altri nascosti" : ""}`),
        pulsante({ testo: "Spegni", titolo: "Torna ai colori del modello", tipo: "testo", su: () => s.colora(null) })));
    }
    if (s.colorazione?.origine === "bcf") {
      parti.push(h("div", { class: "pillola" }, h("span", null, "Colori della segnalazione"),
        pulsante({ testo: "Togli", titolo: "Torna ai colori del modello", tipo: "testo", su: () => s.colora(null) })));
    }
    if (filtri.length) {
      parti.push(h("div", { class: "pillola" }, h("span", null, filtri.join(" · ")),
        pulsante({ testo: "Mostra tutto", tipo: "testo", guida: "mostra-tutto", su: () => s.mostraTutto() })));
    }
    if (this.motore.navigazione === "pianta") {
      parti.push(h("div", { class: "pillola" }, h("span", null, "Pianta"),
        pulsante({ testo: "Esci dalla pianta", tipo: "testo", su: () => void this.#esciDallaPianta() })));
    }
    if (this.motore.navigazione === "persona") {
      parti.push(h("div", { class: "pillola" }, h("span", null, "W A S D per camminare, Q ed E per scendere e salire, doppio clic per spostarsi"),
        pulsante({ testo: "Esci", tipo: "testo", su: () => void this.#cambiaPersona() })));
    }
    sostituisci(this.#stato, parti);
    const o = this.motore.ortografica;
    this.#bProiezione.replaceChildren(icona(o ? "ortografica" : "prospettica"));
    this.#bProiezione.title = o ? "Passa alla vista prospettica" : "Passa alla vista ortografica";
    this.#bProiezione.setAttribute("aria-label", this.#bProiezione.title);
    premi(this.#bPersona, this.motore.navigazione === "persona");
  }
  #disegnaSelezione(): void {
    const s = this.scena;
    const n = quanti(s.selezione);
    this.#selezione.hidden = !n || this.misure.attiva === "volume";
    if (!n) return;
    let nome = plurale(n, "elemento", "elementi");
    if (n === 1) {
      for (const [id, x] of s.selezione) for (const i of x) {
        const m = s.modelli.get(id)!;
        nome = `${nomeClasse(m.elementi[i].classe)}: ${m.nome(i)}`;
      }
    }
    sostituisci(this.#selezione, h("span", { class: "selezione-nome", title: nome }, nome),
      pulsante({ icona: "isola", titolo: "Isola (I)", su: () => s.isola(s.selezione) }),
      pulsante({ icona: "nascondi", titolo: "Nascondi (H)", su: () => s.nascondi(s.selezione) }),
      pulsante({ icona: "fantasma", titolo: "Rendi trasparente il resto (G)", premuto: !!s.fuoco,
        su: () => { s.fantasma(s.fuoco ? null : s.selezione); this.#disegnaSelezione(); } }),
      pulsante({ icona: "inquadra", titolo: "Inquadra (F)", su: () => void this.inquadra(s.selezione) }),
      this.#destra.hidden && pulsante({ icona: "proprieta", titolo: "Proprietà", su: () => { this.#proprietaChiusa = false; this.#mostraProprieta(true); } }),
      pulsante({ icona: "chiudi", titolo: "Annulla la scelta (Esc)", su: () => s.seleziona(new Map()) }));
  }
  /** Nella pagina di AURA apre una finestra a parte, che si sposta anche su un altro schermo; lì passa a schermo intero. */
  #pienoSchermo(): void {
    if (inFinestra) {
      const p = document.fullscreenElement ? document.exitFullscreen() : document.documentElement.requestFullscreen();
      return void p.catch(() => avviso("Il browser non permette lo schermo intero: usa F11."));
    }
    if (!this.versioni.length) return avviso("Apri prima un modello.");
    const aperta = apriFinestra(`aura-bim-${this.sede ?? "sede"}`, () => [
      { tipo: "apri", versioni: this.versioni, modo: "visualizzatore", permesso: this.permesso, tema: this.#tema, sede_id: this.sede, sede_nome: this.#sedeNome },
      ...(this.#pronto && this.scena.modelli.size ? [{ tipo: "vista", dati: this.statoVista() } as const] : []),
    ]);
    if (!aperta) avviso("Il browser ha bloccato la finestra: consenti le finestre a comparsa per AURA e riprova.", "errore");
  }
  #aiuto(): void {
    const righe: [string, string][] = [
      ["Tasto sinistro", "gira intorno al modello"], ["Tasto destro", "sposta"], ["Rotella", "avvicina e allontana"],
      ["Clic", "sceglie un elemento; con Ctrl o Maiusc ne aggiunge"], ["Doppio clic", "inquadra l'elemento"],
      ["F", "inquadra la scelta o tutto"], ["I / H / G", "isola, nascondi, resto in trasparenza"],
      ["T", "mostra di nuovo tutto"], ["C", "apre le classi"], ["Esc", "annulla lo strumento o la scelta"],
      ["Nell'albero delle classi", "frecce per muoversi, Spazio accende o spegne, Invio mostra solo quella riga"],
    ];
    finestra("Aiuto", [
      h("table", { class: "proprieta" }, h("tbody", null, righe.map(([a, b]) => h("tr", null, h("th", { scope: "row" }, a), h("td", null, b))))),
      h("p", { class: "nota" }, "Visualizzazione basata su That Open Engine e three.js (licenza MIT)."),
    ], (c) => [pulsante({ testo: "Chiudi", tipo: "pieno", su: c })]);
  }

  // ---- comandi di camera ----------------------------------------------------------------------------
  async inquadra(s: Insieme | null): Promise<void> {
    if (s && vuoto(s)) return;
    let ids: Map<string, number[]> | undefined;
    if (s) {
      ids = this.#ids(s);
      if (![...ids.values()].some((x) => x.length)) return;
    }
    if (this.motore.navigazione === "persona") await this.motore.naviga("orbita");
    await this.motore.inquadra(ids);
    this.#disegnaStato();
  }
  async primoPiano(gruppi: Insieme[]): Promise<void> {
    const pieni = gruppi.filter((g) => !vuoto(this.scena.espandi(g)));
    if (!pieni.length) return avviso("Gli elementi richiesti non hanno una geometria da mostrare.");
    const tutti: Insieme = new Map();
    for (const g of pieni) for (const [id, x] of this.scena.espandi(g)) for (const i of x) aggiungi(tutti, id, i);
    const misure = await Promise.all(pieni.map(async (g) => {
      const m = (await this.motore.riquadro(this.#ids(g))).getSize(new Vector3());
      return m.x * m.y * m.z;
    }));
    this.scena.mostraInPrimoPiano(pieni.map((g, k) => {
      const n = quanti(g);
      let etichetta = plurale(n, "elemento", "elementi");
      if (n === 1) for (const [id, x] of g) for (const i of x) etichetta = this.scena.modelli.get(id)!.nome(i);
      // il più grande dei due lascia vedere l'altro, che spesso ci passa dentro
      const altro = misure[1 - k];
      const sopra = pieni.length === 2 && (misure[k] > altro || (misure[k] === altro && k === 0));
      return { etichetta, colore: COPPIA[k % 2], elementi: g, quanti: n, opacita: sopra ? 0.45 : 1 };
    }));
    await this.inquadra(tutti);
  }
  #ids(s: Insieme): Map<string, number[]> {
    return new Map([...this.scena.espandi(s)].map(([id, x]) => [id, this.scena.modelli.get(id)!.idDi(x)]));
  }
  async #cambiaProiezione(): Promise<void> {
    if (this.motore.navigazione === "pianta") await this.motore.naviga("orbita");
    await this.motore.proiezione(!this.motore.ortografica);
    this.#disegnaStato();
  }
  async #cambiaPersona(): Promise<void> {
    const entra = this.motore.navigazione !== "persona";
    await this.motore.naviga(entra ? "persona" : "orbita");
    if (entra) this.#tela.focus();
    this.#disegnaStato();
  }
  async #esciDallaPianta(): Promise<void> {
    for (const s of [...this.sezioni.elenco]) if (s.nome.startsWith("Pianta")) this.sezioni.togli(s.id);
    await this.motore.naviga("orbita");
    await this.motore.proiezione(false);
    await this.motore.vista("assonometria");
    this.#disegnaStato();
  }

  // ---- puntatore e tastiera -------------------------------------------------------------------------
  #eventi(): void {
    const t = this.#tela;
    let giu: { x: number; y: number; id: number } | null = null;
    let ultimo = 0;
    t.addEventListener("pointerdown", (e) => {
      giu = e.button === 0 && e.isPrimary ? { x: e.clientX, y: e.clientY, id: e.pointerId } : null;
      // CameraControls blocca il fuoco: senza, le scorciatoie andrebbero al pannello
      t.classList.add("topo"); // il bordo del fuoco serve solo a chi usa la tastiera
      t.focus({ preventScroll: true });
    }, true);
    window.addEventListener("pointerup", (e) => {
      if (!giu || giu.id !== e.pointerId) return;
      const fermo = Math.hypot(e.clientX - giu.x, e.clientY - giu.y) < 5;
      giu = null;
      if (!fermo) return;
      const adesso = performance.now();
      const doppio = adesso - ultimo < 350;
      ultimo = doppio ? 0 : adesso;
      void this.#tocco(e, doppio).catch((x) => avviso(messaggioErrore(x), "errore"));
    });
    window.addEventListener("keydown", (e) => {
      if (e.key === "Tab") t.classList.remove("topo");
      this.#tasto(e);
    });
    window.addEventListener("keyup", (e) => this.motore.tasto(e.code, false));
    window.addEventListener("blur", () => this.motore.fermaTasti());
    window.addEventListener("resize", ritarda(() => {
      if (this.#aperto && !this.#destra.hidden && !this.#insieme(!!this.#aperto.largo)) this.#mostraProprieta(false);
    }, 100));

    const { scena } = this;
    scena.su("visibilita", ritarda(() => { this.#disegnaStato(); this.#disegnaSelezione(); }, 20));
    scena.su("colori", () => this.#disegnaStato());
    scena.su("selezione", () => {
      this.#disegnaSelezione();
      // un clic sul modello non deve far sparire il pannello con cui si sta lavorando
      const posto = !stretto() && (!this.#aperto || this.#insieme(!!this.#aperto.largo));
      if (!vuoto(scena.selezione) && posto && !this.#proprietaChiusa && !this.#comandoApp && !this.misure.attiva) this.#mostraProprieta(true);
      invia({ tipo: "selezione", elementi: scena.elencoSelezione(5000, scena.inEsame()) });
    });
    // il taglio a pianta cambia la navigazione: la riga di stato si aggiorna con le sezioni
    const prima = this.sezioni.suCambio;
    this.sezioni.suCambio = () => {
      prima?.();
      setTimeout(() => this.#disegnaStato(), 50);
    };
    this.motore.suCamera = ritarda(() => this.#disegnaStato(), 200);
  }
  async #tocco(e: PointerEvent, doppio: boolean): Promise<void> {
    if (this.misure.attiva) {
      if (doppio && this.misure.attiva === "area") return this.misure.concludi();
      return this.misure.tocca(e.clientX, e.clientY);
    }
    if (this.#nuvole.aspetta) return this.#nuvole.tocca(e.clientX, e.clientY);
    if (this.#piante.aspetta) return this.#piante.tocca(e.clientX, e.clientY);
    await this.scena.applica(); // un elemento appena nascosto non si deve poter toccare
    const c = await this.motore.colpisci(e.clientX, e.clientY);
    if (this.#sezioniPannello.aspettaFaccia) {
      if (!c?.normale) return avviso("Qui non c'è una faccia: tocca il modello.");
      this.#sezioniPannello.prendiFaccia(false);
      this.sezioni.crea("Su una faccia", c.normale.clone().negate(), c.punto);
      return;
    }
    if (doppio && c && this.motore.navigazione === "persona") return this.motore.entra(c.punto);
    const m = c ? this.scena.modelli.get(c.versione) : undefined;
    const i = c ? m?.posizione(c.id) : undefined;
    const aggiunge = e.ctrlKey || e.metaKey || e.shiftKey;
    if (!c || i === undefined) {
      if (!aggiunge) this.scena.seleziona(new Map());
      return;
    }
    if (doppio) {
      const s = new Map([[c.versione, new Set([i])]]);
      this.scena.seleziona(s);
      return this.inquadra(s);
    }
    if (!aggiunge) return this.scena.seleziona(new Map([[c.versione, new Set([i])]]));
    const s: Insieme = new Map([...this.scena.selezione].map(([k, x]) => [k, new Set(x)]));
    const x = s.get(c.versione) ?? new Set<number>();
    if (!x.delete(i)) x.add(i);
    s.set(c.versione, x);
    this.scena.seleziona(s);
  }
  #tasto(e: KeyboardEvent): void {
    const el = e.target as HTMLElement;
    if (document.querySelector("dialog[open]")) return;
    const scrive = el.matches?.("input:not([type=checkbox]):not([type=range]), select, textarea");
    if (!scrive && !el.closest?.(".lista, .foglio") && !e.ctrlKey && !e.metaKey && !e.altKey && this.motore.tasto(e.code, true)) {
      e.preventDefault();
      return;
    }
    if (e.key === "Escape") {
      if (scrive) return el.blur();
      if (this.#carta.esci()) return;
      if (this.#sezioniPannello.aspettaFaccia) return this.#sezioniPannello.prendiFaccia(false);
      if (this.misure.attiva) return this.misure.annulla();
      if (this.#nuvole.aspetta) return this.#nuvole.annulla();
      if (this.#piante.aspetta) return this.#piante.annulla();
      if (!vuoto(this.scena.selezione)) return this.scena.seleziona(new Map());
      if (this.scena.primoPiano) return this.scena.vistaNormale();
      if (this.motore.navigazione === "persona") return void this.#cambiaPersona();
      return;
    }
    if (scrive || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Enter" && this.misure.attiva && !el.closest("button")) return this.misure.concludi();
    const s = this.scena;
    const scelta = !vuoto(s.selezione);
    switch (e.key.toLowerCase()) {
      case "f": return void this.inquadra(scelta ? s.selezione : null);
      case "i": return scelta ? s.isola(s.selezione) : undefined;
      case "h": return scelta ? s.nascondi(s.selezione) : undefined;
      case "g": return s.fantasma(s.fuoco || !scelta ? null : s.selezione);
      case "t": return s.mostraTutto();
      case "c": return this.apri("classi", true);
    }
  }

  // ---- modelli --------------------------------------------------------------------------------------
  /** Apre un insieme di versioni: quelle già aperte restano, le altre si chiudono. */
  async apriVersioni(versioni: VersioneAperta[]): Promise<void> {
    const viste = new Set<string>();
    versioni = versioni.filter((v) => typeof v?.id === "string" && !viste.has(v.id) && !!viste.add(v.id));
    const giro = ++this.#giro;
    this.#stop?.abort();
    const stop = (this.#stop = new AbortController());
    this.#pronto = false;
    this.#dopo = [];
    // un lavoro per volta: una richiesta nuova ferma quella in corso e ne aspetta la chiusura
    const lavoro = this.#coda.then(async () => {
      if (giro !== this.#giro) return;
      this.versioni = versioni;
      const tenere = new Set(versioni.map((v) => v.id));
      for (const id of [...this.scena.modelli.keys()]) {
        if (tenere.has(id)) continue;
        this.scena.togliModello(id);
        await this.motore.scarica(id);
      }
      for (const id of [...this.#caricamenti.keys()]) if (!tenere.has(id) || this.#caricamenti.get(id)!.stato !== "pronto") this.#caricamenti.delete(id);
      const primi = this.scena.modelli.size === 0;
      if (primi) {
        this.sezioni.togliTutte();
        this.misure.togliTutte();
      }
      // un modello per volta: la memoria di picco resta quella di uno solo
      for (const v of versioni) {
        const m = this.scena.modelli.get(v.id);
        if (m) {
          m.titolo = v.titolo;
          m.disciplina = v.disciplina || "altro";
          continue;
        }
        if (giro !== this.#giro) return;
        await this.#carica(v, stop.signal);
        if (giro !== this.#giro) return;
        if (this.scena.modelli.size === 1 && primi) await this.motore.vista("assonometria", false);
      }
      if (giro !== this.#giro) return;
      if (primi && this.scena.modelli.size > 1) await this.motore.inquadra();
      this.scena.aggiornata();
      this.#disegnaCarico();
      void this.dintorni.aggiorna();
      this.#pronto = true;
      this.#aperto?.mostra?.(); // un pannello aperto prima dei modelli rilegge campi e piani
      invia({ tipo: "caricato", versioni: [...this.scena.modelli.keys()] });
      for (const f of this.#dopo.splice(0)) f();
    });
    this.#coda = lavoro.catch((e) => {
      this.#pronto = true;
      this.#errore(e);
    });
    await this.#coda;
  }
  riprova(id: string): void {
    this.#caricamenti.delete(id);
    void this.apriVersioni(this.versioni);
  }
  #segna(id: string, s: StatoCaricamento): void {
    this.#caricamenti.set(id, s);
    this.#disegnaCarico();
  }
  async #carica(v: VersioneAperta, stop: AbortSignal): Promise<void> {
    const mb = (n: number) => `${(n / 1048576).toLocaleString("it-IT", { maximumFractionDigits: 1 })} MB`;
    try {
      this.#segna(v.id, { stato: "scarica", quota: null, testo: "Scarico il modello…" });
      const [frag, indice] = await Promise.all([
        api.frag(v.id, (l, t) => this.#segna(v.id, { stato: "scarica", quota: t ? l / t : null, testo: `Scarico il modello: ${mb(l)}${t ? ` di ${mb(t)}` : ""}` }), stop),
        api.indice(v.id, stop),
      ]);
      if (!Array.isArray(indice?.elementi)) throw new Error("L'indice del modello non è leggibile: serve una nuova conversione.");
      this.#segna(v.id, { stato: "prepara", quota: null, testo: "Preparo la geometria…" });
      const { geometria, albero } = await this.motore.carica(v.id, frag, (q) =>
        this.#segna(v.id, { stato: "prepara", quota: q, testo: "Preparo la geometria…" }));
      if (stop.aborted) {
        await this.motore.scarica(v.id);
        return;
      }
      const noti = new Set(indice.elementi.map((e) => e.id));
      const cercati = new Set(geometria.filter((id) => !noti.has(id)));
      const mancanti: ElementoIndice[] = [...(await this.motore.classiDi(v.id, cercati))]
        .map(([id, classe]) => ({ id, guid: "", classe: nomeIfc(classe) }));
      this.scena.aggiungiModello(new Modello(v, indice, albero, geometria, mancanti));
      this.#segna(v.id, { stato: "pronto", quota: 1, testo: "" });
    } catch (e) {
      if (stop.aborted) return;
      this.#segna(v.id, { stato: "errore", quota: null, testo: messaggioErrore(e) });
      this.#errore(new Error(`${v.titolo}: ${messaggioErrore(e)}`));
    }
  }
  #disegnaCarico(): void {
    const attivi = this.versioni.filter((v) => ["scarica", "prepara"].includes(this.#caricamenti.get(v.id)?.stato ?? ""));
    this.#carico.hidden = !attivi.length && (!!this.scena.modelli.size || this.#soloNuvole);
    const fatti = this.versioni.filter((v) => this.#caricamenti.get(v.id)?.stato === "pronto").length;
    sostituisci(this.#carico, attivi.length
      ? attivi.map((v) => {
          const s = this.#caricamenti.get(v.id)!;
          return h("div", null, h("strong", null, v.titolo), h("p", { class: "nota" }, s.testo),
            h("progress", s.quota == null ? { "aria-label": s.testo } : { value: s.quota, max: "1", "aria-label": s.testo }),
            this.versioni.length > 1 && h("p", { class: "nota" }, `Modello ${fatti + 1} di ${this.versioni.length}`));
        })
      : this.versioni.some((v) => this.#caricamenti.get(v.id)?.stato === "errore")
        ? h("p", null, "Nessun modello si è aperto. I motivi sono nel pannello «Modelli».")
        : h("p", null, "Nessun modello scelto: sceglili nella scheda Modelli."));
    const p = this.#pannelli.get("modelli") as PannelloModelli;
    if (this.#aperto === p) p.aggiorna();
  }
  #errore(e: unknown): void {
    const messaggio = messaggioErrore(e);
    avviso(messaggio, "errore");
    invia({ tipo: "errore", messaggio });
  }

  // ---- viste ----------------------------------------------------------------------------------------
  statoVista(): DatiVista {
    const s = this.scena;
    const guid = (x: Insieme) => Object.fromEntries([...x].map(([id, y]) =>
      [id, s.guidDi(new Map([[id, y]]))] as const).filter(([, g]) => g.length));
    const colora = s.colorazione?.origine.startsWith("campo:") ? s.colorazione.origine.slice(6) : null;
    const lente = s.colorazioneScelta?.lente;
    return {
      formato: 1, versioni: [...s.modelli.keys()], camera: this.motore.camera(), modelli_spenti: [...s.modelliSpenti],
      classi_spente: Object.fromEntries([...s.vociSpente].map(([id, v]) => [id, [...v].map((k) => s.modelli.get(id)!.voci[k].chiave)])),
      nascosti: guid(s.nascosti), isolati: s.isolati ? guid(s.isolati) : null, fantasma: !!s.fuoco,
      selezione: s.elencoSelezione(5000, s.inEsame()).map(({ versione, guid: g }) => ({ versione, guid: g })).filter((x) => x.guid),
      sezioni: this.sezioni.dati(), colora, contesto: this.dintorni.dati(),
      ...(lente ? { lente: lente.id, lente_dati: { titolo: lente.titolo, dati: lente.dati } } : {}),
      ...(this.#nuvole.usato ? { nuvole: this.#nuvole.accese() } : {}),
      ...(this.#piante.usato ? { piante: this.#piante.accese() } : {}),
    };
  }
  async ripristinaVista(d: DatiVista): Promise<void> {
    if (!d || d.formato !== 1 || !d.camera) return avviso("Questa vista ha un formato che non si legge.", "errore");
    const s = this.scena;
    const colori = (await this.#coloriVista(d)) ?? (d.colora ? coloraPer(s.modelli.values(), d.colora) : null);
    const manca = (d.versioni ?? []).filter((v) => !s.modelli.has(v)).length;
    if (manca) avviso(`${plurale(manca, "modello della vista non è aperto", "modelli della vista non sono aperti")}: si vede solo il resto.`);
    const daGuid = (x: Record<string, string[]> | null | undefined): Insieme =>
      s.daRiferimenti(Object.entries(x ?? {}).flatMap(([versione, g]) => g.map((guid) => ({ versione, guid }))));
    s.primoPiano = null;
    s.forzati = null;
    s.modelliSpenti.clear();
    for (const v of d.modelli_spenti ?? []) if (s.modelli.has(v)) s.modelliSpenti.add(v);
    for (const [id, m] of s.modelli) {
      const chiavi = d.classi_spente?.[id];
      s.vociSpente.set(id, chiavi ? new Set(m.voci.flatMap((v, i) => (chiavi.includes(v.chiave) ? [i] : []))) : new Set(m.vociSpenteIniziali()));
    }
    s.nascosti = daGuid(d.nascosti);
    s.isolati = d.isolati ? daGuid(d.isolati) : null;
    s.selezione = s.daRiferimenti(d.selezione ?? []);
    s.fuoco = d.fantasma && !vuoto(s.selezione) ? s.espandi(s.selezione) : null;
    s.colorazione = colori;
    this.#comandoApp = true;
    s.aggiornata();
    this.#comandoApp = false;
    this.sezioni.ripristina(d.sezioni ?? []);
    if (d.nuvole) void this.#nuvole.mostraRilievi(d.nuvole).catch((e) => this.#errore(e));
    if (d.piante) void this.#piante.mostraPiante(d.piante, false).catch((e) => this.#errore(e));
    if (d.contesto?.acceso) void this.dintorni.accendi(d.contesto);
    else if (d.contesto && this.dintorni.acceso) this.dintorni.spegni();
    await this.motore.impostaCamera(d.camera);
    this.#disegnaStato();
  }

  /** I colori della lente di una vista: quella salvata com'è adesso, o la copia nella vista se non si può più leggere. */
  async #coloriVista(d: DatiVista): Promise<Colorazione | null> {
    if (!d.lente && !d.lente_dati) return null;
    let lente: LenteAttiva | null = null;
    if (d.lente) lente = await leggiLente(this.scena, d.lente).catch(() => null);
    try {
      if (!lente && d.lente_dati) {
        lente = { id: null, titolo: d.lente_dati.titolo, dati: controllaDati(d.lente_dati.dati) };
        await preparaLente(this.scena, lente).catch(() => undefined);
        if (d.lente) avviso(`La lente «${lente.titolo}» non si può più leggere: uso la copia salvata nella vista.`);
      }
      if (lente) return calcolaLente(this.scena, lente);
    } catch {
      /* copia illeggibile: si dice sotto */
    }
    avviso("La lente di questa vista non c'è più: i colori non si possono mostrare.");
    return null;
  }

  async viewpoint(): Promise<{ bcf: ViewpointBcf; immagine: string }> {
    const s = this.scena;
    const maniglie = this.sezioni.maniglieVisibili;
    this.sezioni.mostraManiglie(false);
    const bcf = creaViewpoint(this.motore, this.sezioni);
    // si scrive l'elenco più corto: i visibili o i nascosti
    const visti: string[] = [];
    const nascosti: string[] = [];
    let spazi = false, aperture = false;
    for (const m of s.modelli.values()) {
      for (let i = 0; i < m.elementi.length; i++) {
        const e = m.elementi[i];
        if (!m.geometria[i] || !e.guid) continue;
        const v = s.visibile(m, i);
        const classe = chiaveClasse(e.classe);
        if (SPENTE_ALL_APERTURA.has(classe)) {
          // per locali e aperture il BCF ha un'indicazione apposta
          if (v && classe === "IFCSPACE") spazi = true;
          if (v && classe.startsWith("IFCOPENING")) aperture = true;
          if (!v) continue;
        }
        (v ? visti : nascosti).push(e.guid);
      }
    }
    const predefinita = nascosti.length <= visti.length;
    bcf.components = {
      selection: s.guidDi(s.inEsame()).map((g) => ({ ifc_guid: g })),
      visibility: {
        default_visibility: predefinita, exceptions: (predefinita ? nascosti : visti).map((g) => ({ ifc_guid: g })),
        view_setup_hints: { spaces_visible: spazi, space_boundaries_visible: false, openings_visible: aperture },
      },
      // chi riapre la vista accende tutto ciò che è colorato: gli elementi che la simulazione nasconde non ci vanno
      coloring: (s.colorazione?.voci ?? []).filter((v) => (v.opacita ?? 1) > 0.2).map((v) => ({
        color: v.colore.slice(1).toUpperCase(), components: s.guidDi(v.elementi).map((g) => ({ ifc_guid: g })),
      })).filter((v) => v.components.length),
    };
    if (s.colorazione?.lente) this.#lenteNelViewpoint(bcf, s.colorazione);
    const immagine = await this.motore.immagine();
    this.sezioni.mostraManiglie(maniglie);
    return { bcf, immagine };
  }
  /**
   * La lente nel viewpoint: i colori nel `coloring` del BCF (con l'opacità in testa, AARRGGBB, come vuole lo standard),
   * solo degli elementi che si vedono, perché chi riapre la vista accende tutto ciò che è colorato. I nomi delle regole
   * e gli altri elementi in trasparenza il BCF non li prevede: stanno in `lente`, che resta in AURA.
   */
  #lenteNelViewpoint(bcf: ViewpointBcf, c: Colorazione): void {
    const s = this.scena;
    const altri = c.altri ?? null;
    const voci = c.voci.filter((v) => v.opacita !== 0).map((v) => ({ nome: v.etichetta, colore: v.colore, opacita: v.opacita ?? 1, elementi: v.elementi }));
    if (altri?.colore && altri.opacita > 0) {
      const resto: Insieme = new Map();
      for (const m of s.modelli.values()) for (let i = 0; i < m.elementi.length; i++) {
        if (m.geometria[i] && !c.voci.some((v) => v.elementi.get(m.id)?.has(i))) aggiungi(resto, m.id, i);
      }
      voci.push({ nome: "Altri elementi", colore: altri.colore, opacita: altri.opacita, elementi: resto });
    }
    const piene = voci.map((v) => ({ v, guid: s.guidDi(new Map([...v.elementi].map(([id, x]) =>
      [id, new Set([...x].filter((i) => s.visibile(s.modelli.get(id)!, i)))]))) })).filter((x) => x.guid.length);
    bcf.components!.coloring = piene.map(({ v, guid }) => ({
      color: `${v.opacita < 1 ? Math.round(v.opacita * 255).toString(16).padStart(2, "0") : ""}${v.colore.slice(1)}`.toUpperCase(),
      components: guid.map((g) => ({ ifc_guid: g })),
    }));
    bcf.lente = { id: c.lente!.id, titolo: c.lente!.titolo, voci: piene.map(({ v }) => ({ nome: v.nome, colore: v.colore })), altri: altri?.colore ? null : altri };
  }
  /** [fuoco]: gli elementi colorati restano pieni e il resto trasparente (un'interferenza sta quasi sempre dietro un muro). */
  async ripristinaBcf(v: ViewpointBcf, fuoco = false): Promise<void> {
    const s = this.scena;
    const guid = (x?: { ifc_guid: string | null }[]) => s.daGuid((x ?? []).flatMap((y) => (y.ifc_guid ? [y.ifc_guid] : [])));
    s.nascosti = new Map();
    s.isolati = null;
    s.fuoco = null;
    s.primoPiano = null;
    s.modelliSpenti.clear();
    for (const [id, m] of s.modelli) s.vociSpente.set(id, new Set(m.vociSpenteIniziali()));
    const vis = v.components?.visibility;
    if (vis) {
      const eccezioni = s.espandi(guid(vis.exceptions));
      if (vis.default_visibility === false) {
        // senza eccezioni riconosciute si vedrebbe il vuoto: meglio tutto il modello
        if (!vuoto(eccezioni)) s.isolati = eccezioni;
      } else s.nascosti = eccezioni;
    }
    s.selezione = guid(v.components?.selection);
    const colori = (v.components?.coloring ?? []).map((c, k) => {
      const e = s.espandi(guid(c.components));
      const cifre = c.color.replace(/^#/, "");
      const colore = `#${cifre.slice(-6)}`;
      const nome = v.lente?.voci?.[k]; // il nome vale solo se il colore è ancora il suo
      // un'opacità di zero non si crede: farebbe sparire proprio ciò che si vuole mostrare
      const opacita = cifre.length === 8 ? Math.round((parseInt(cifre.slice(0, 2), 16) / 255) * 100) / 100 || 1 : 1;
      return { etichetta: nome && nome.colore.toLowerCase() === colore.toLowerCase() ? nome.nome : colore, colore, elementi: e, quanti: quanti(e), opacita };
    }).filter((c) => /^#[0-9a-f]{6}$/i.test(c.colore));
    const altri = v.lente?.altri && v.lente.altri.opacita > 0 ? v.lente.altri : null;
    s.colorazione = colori.length || altri
      ? { origine: "bcf", titolo: v.lente ? `segnalazione, lente «${v.lente.titolo}»` : "segnalazione BCF", voci: colori, altri } : null;
    // ciò di cui parla la segnalazione si vede anche se la sua classe è spenta
    const citati: Insieme = new Map();
    for (const x of [s.espandi(s.selezione), ...colori.map((c) => c.elementi)]) for (const [id, y] of x) for (const i of y) aggiungi(citati, id, i);
    s.forzati = vuoto(citati) ? null : citati;
    // i colori della segnalazione si vedono solo se la scelta non li copre
    if (colori.length && !v.lente) s.selezione = new Map();
    if (fuoco && !s.isolati) {
      const e = guid((v.components?.coloring ?? []).flatMap((c) => c.components));
      if (!vuoto(e)) s.fuoco = s.espandi(e);
    }
    this.#comandoApp = true;
    s.aggiornata();
    this.#comandoApp = false;
    await ripristinaViewpoint(this.motore, this.sezioni, v);
    this.#disegnaStato();
  }

  // ---- messaggi dell'app ----------------------------------------------------------------------------
  #quandoPronto(f: () => void): void {
    if (this.#pronto) f();
    else this.#dopo.push(f);
  }
  #lavoroTavole: AbortController | null = null;
  /** Stampe e generazioni: una per volta, la nuova ferma quella di prima. */
  #suTavole(f: (s: AbortSignal) => Promise<void>): void {
    this.#lavoroTavole?.abort();
    const c = (this.#lavoroTavole = new AbortController());
    void f(c.signal).catch((e) => this.#errore(e));
  }
  ricevi(m: MessaggioIn): void {
    const provaci = (p: Promise<unknown>) => void p.catch((e) => this.#errore(e));
    switch (m.tipo) {
      case "apri": {
        const tavola = m.modo === "carta" && typeof m.tavola === "string" ? m.tavola : null;
        const versioni = Array.isArray(m.versioni) ? m.versioni : tavola ? this.versioni : null;
        if (!versioni) return this.#errore(new Error("Richiesta di apertura senza versioni."));
        // il messaggio di una sola tavola può non ripetere ciò che l'app ha già detto
        if (m.permesso || !tavola) this.permesso = m.permesso === "usa" ? "usa" : "mostra";
        if (m.sede_id !== undefined || !tavola) this.sede = m.sede_id ?? null;
        if (m.sede_nome !== undefined || !tavola) this.#sedeNome = m.sede_nome ?? "";
        if (inFinestra) document.title = this.#sedeNome || "AURA – Visualizzatore BIM";
        if (m.tema || !tavola) this.tema(m.tema === "scuro" ? "scuro" : "chiaro");
        const id = MODI[m.modo ?? "visualizzatore"] ?? "classi";
        const nuvole = Array.isArray(m.nuvole) ? m.nuvole.filter((x) => typeof x === "string") : [];
        this.#soloNuvole = !versioni.length && nuvole.length > 0;
        // sul telefono il modello viene prima dell'elenco
        const caricato = this.apriVersioni(versioni).then(() => (nuvole.length ? this.#nuvole.mostraRilievi(nuvole) : undefined));
        // in «Verifica progetto» gli esiti stanno già nel riquadro dell'app: il modello prende tutto lo spazio
        if (m.modo === "verifica") {
          this.chiudiPannello();
          this.#mostraProprieta(false);
        } else if (this.#aperto?.id === id) this.#aperto.mostra?.();
        else if (m.modo && m.modo !== "visualizzatore") this.apri(id);
        else if (!stretto() && !this.#aperto) this.apri(nuvole.length ? "nuvole" : id);
        // le finestre aprono da sé i loro modelli: non serve aspettare quelli del 3D
        if (tavola) provaci(this.#carta.apriTavola(tavola));
        // nella finestra a parte c'è posto per le due tabelle laterali: classi a sinistra, proprietà a destra
        if (inFinestra && this.#insieme(!!this.#aperto?.largo)) this.#mostraProprieta(true);
        if (m.verifica) {
          const v = m.verifica;
          this.#quandoPronto(() => { this.apri("verifica"); provaci(this.#verifica.apriVerifica(v)); });
        }
        provaci(caricato);
        return;
      }
      case "evidenzia":
        return this.#quandoPronto(() => {
          const s = this.scena.daRiferimenti(Array.isArray(m.elementi) ? m.elementi : []);
          if (vuoto(s)) {
            this.scena.seleziona(s);
            this.scena.vistaNormale();
            if (m.elementi?.length) avviso("Gli elementi richiesti non sono nei modelli aperti.");
            return;
          }
          if (m.zoom !== false) {
            // due elementi (un'interferenza): un colore ciascuno; altrimenti un gruppo solo
            const gruppi = Array.isArray(m.gruppi) ? m.gruppi.map((g) => this.scena.daRiferimenti(g)).filter((g) => !vuoto(g))
              : m.elementi.length === 2 ? m.elementi.map((e) => this.scena.daRiferimenti([e])).filter((g) => !vuoto(g)) : [s];
            provaci(this.primoPiano(gruppi));
            return;
          }
          this.#comandoApp = true;
          this.scena.seleziona(s);
          this.#comandoApp = false;
        });
      case "vista":
        return this.#quandoPronto(() => {
          const d = m.dati as DatiVista & ViewpointBcf;
          provaci(d?.formato === 1 ? this.ripristinaVista(d) : this.ripristinaBcf(d, m.fuoco === true));
        });
      case "piante":
        return this.#quandoPronto(() => {
          this.apri("piante");
          provaci(this.#piante.mostraPiante(Array.isArray(m.piante) ? m.piante.filter((x) => typeof x === "string") : []));
        });
      case "stampa":
        return this.#suTavole((s) => eseguiStampa(Array.isArray(m.tavole) ? m.tavole : [], m.opzioni ?? {}, { calcola, libera, di: invia }, s));
      case "genera":
        return this.#suTavole((s) => genera(m.richiesta, { calcola, libera, di: invia }, s));
      case "annulla":
        return this.#lavoroTavole?.abort();
      case "stato?":
        return this.#quandoPronto(() => invia({ tipo: "stato", dati: this.statoVista() }));
      case "viewpoint?":
        segnalaGuida("viewpoint");
        return this.#quandoPronto(() => provaci(this.viewpoint().then((v) => invia({ tipo: "viewpoint", ...v }))));
    }
  }
}
