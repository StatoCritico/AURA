import { calcola, chiaveDisegno, Finestre, interrotto, riquadroModelli } from "../adattatore/finestre";
import { apiCarta } from "../api";
import { chiaveClasse, nomeClasse, SPENTE_ALL_APERTURA } from "../dati/classi_it";
import type { Annotazione, Cartiglio, DisegnoFinestra, Finestra, Foglio, Penne, Soggetto, Vec2, Vec3 } from "../dati/foglio";
import { PENNE } from "../dati/foglio";
import { CARTIGLIO_AURA, type Contorno, ingombroCartiglio, valoriCartiglio } from "../dati/foglio_disegno";
import { testoScala, titoloFinestra, trasformaFinestra } from "../dati/foglio_geometria";
import {
  aggiungiAnnotazione, aggiungiFinestra, areaUtile, carta, conAnnotazione, conFinestra, copia, finestraNuova, foglioNuovo, incolla, leggiAppunti,
  leggiFoglio, NOMI_CARTA, nuovoId, ordina, orizzontale, postoComunque, postoLibero, scalaAdatta, SCALE_FINESTRA, scaleDa, Storia, togli,
} from "../dati/foglio_modifica";
import type { Modello } from "../dati/modello";
import { PittoreCanvas } from "../dati/tavola";
import { Salvataggio, type StatoSalvataggio } from "../dati/salvataggio";
import type { LenteBreve, SegnalazioneCarta, SerieTavole, Tavola, TavolaBreve } from "../dati/tavole_tipi";
import { invia } from "../messaggi";
import type { Riquadro } from "../tipi";
import { avviso, campo, finestra as dialogo, interruttore, pulsante, scelta } from "../ui/comuni";
import { h, messaggioErrore, nomeFile, numero, plurale, ritarda, scaricaFile, sostituisci } from "../ui/dom";
import { daPunti, distanzaQuota, type Ospite, type Strumento, TelaCarta } from "./carta_tela";
import type { Contesto, Pannello } from "./contesto";

const STRUMENTI: { id: Strumento; icona: string; titolo: string; aiuto: string; mostra?: boolean }[] = [
  { id: "scegli", icona: "puntatore", titolo: "Scegli e sposta", aiuto: "" },
  { id: "quota", icona: "misure", titolo: "Quota", aiuto: "Tocca due punti del disegno, poi dove mettere la quota. Il segno si aggancia agli estremi delle linee." },
  { id: "testo", icona: "testo", titolo: "Testo", aiuto: "Tocca dove comincia il testo." },
  { id: "linea", icona: "linea", titolo: "Linea", aiuto: "Trascina, oppure tocca i due estremi. Con Maiusc resta diritta." },
  { id: "freccia", icona: "freccia_segno", titolo: "Freccia", aiuto: "Trascina verso la punta, oppure tocca i due estremi." },
  { id: "rettangolo", icona: "rettangolo", titolo: "Rettangolo", aiuto: "Trascina da un angolo all'altro." },
  { id: "nuvola", icona: "nuvola", titolo: "Nuvola di revisione", aiuto: "Trascina intorno a ciò che è cambiato." },
  { id: "nord", icona: "nord", titolo: "Freccia del nord", aiuto: "Tocca dove metterla. L'angolo si scrive nelle proprietà." },
  { id: "scala_grafica", icona: "scala_grafica", titolo: "Scala grafica", aiuto: "Tocca dove metterla: segue la scala della finestra scelta." },
  { id: "legenda", icona: "legenda", titolo: "Legenda di una lente", aiuto: "Tocca dove metterla: usa la lente della finestra scelta." },
  { id: "segnalazione", icona: "segnalazione", titolo: "Segnalazione", aiuto: "Tocca il punto del foglio di cui vuoi parlare." },
];
const DIREZIONI: { valore: string; testo: string; d: Vec3 }[] = [
  { valore: "se", testo: "Assonometria da sud-est", d: [-1, 1, -0.8] }, { valore: "so", testo: "Assonometria da sud-ovest", d: [1, 1, -0.8] },
  { valore: "ne", testo: "Assonometria da nord-est", d: [-1, -1, -0.8] }, { valore: "no", testo: "Assonometria da nord-ovest", d: [1, -1, -0.8] },
];
const LATI = [["fronte", "Prospetto fronte"], ["retro", "Prospetto retro"], ["sinistra", "Prospetto sinistro"], ["destra", "Prospetto destro"]] as const;
const NOMI_PENNE: Record<keyof Penne, string> = {
  sezione: "Linee tagliate", proiezione: "Linee in vista", nascoste: "Linee nascoste", quote: "Quote", testi: "Testi", segni: "Segni e nuvole", squadratura: "Squadratura",
};
const NOMI_ANNOTAZIONI: Record<Annotazione["tipo"], string> = {
  testo: "Testo", linea: "Linea", freccia: "Freccia", rettangolo: "Rettangolo", nuvola: "Nuvola di revisione", nord: "Freccia del nord",
  scala_grafica: "Scala grafica", legenda: "Legenda", immagine: "Immagine", segnalazione: "Segnalazione",
};
const APPUNTI = "aura-carta-appunti";
let appunti: string | null = null; // se sessionStorage non basta (immagini) restano almeno in questa pagina

type Lavoro = { chiave: string; testo: string; errore: string | null; stop: AbortController | null };

/** Spazio carta: fogli con finestre in scala sul modello, annotazioni, cartiglio, stampa (progettazione/aura_bim_2.md). */
export class PannelloCarta implements Pannello, Ospite {
  readonly id = "carta";
  readonly titolo = "Spazio carta";
  readonly elemento = h("div", { class: "pannello-corpo carta-pannello" });
  readonly foglioElemento: HTMLElement;
  readonly #finestre: Finestre;
  readonly #tela: TelaCarta;

  #tavola: Tavola | null = null;
  #storia: Storia | null = null;
  #salva: Salvataggio | null = null;
  #serie: SerieTavole[] | null = null;
  #serieScelta: string | null = null;
  #tavole: TavolaBreve[] | null = null;
  #errore: string | null = null;
  #carica = false;
  #cartigli: { id: string; nome: string; dati?: unknown }[] = [];
  #lenti: LenteBreve[] = [];
  #segnalazioni: SegnalazioneCarta[] = [];
  #contorno: Contorno = {};
  /** ultimo disegno di ogni finestra: resta sotto gli occhi mentre si calcola quello nuovo */
  #disegni = new Map<string, DisegnoFinestra>();
  /** da che cosa viene ogni disegno: spostare o cambiare scala non lo rifà */
  #fatti = new Map<string, string>();
  #lavori = new Map<string, Lavoro>();
  #modelli = new Map<string, Modello>();
  #giro = 0;
  #aperte = new Set(["nuova", "foglio"]);
  #barra = h("div", { class: "carta-barra", role: "toolbar", "aria-label": "Strumenti del foglio" });
  #aiuto = h("p", { class: "carta-aiuto", role: "status", hidden: true });
  #stato = h("span", { class: "carta-stato", role: "status", "data-guida": "carta-stato" });
  #percento = h("button", { type: "button", class: "carta-zoom", title: "Vedi tutto il foglio (0)", onclick: () => this.#tela.adatta() });

  constructor(private readonly c: Contesto) {
    this.#finestre = new Finestre(c.motore, c.scena, () => c.versioni);
    this.#tela = new TelaCarta(this);
    this.#tela.suVista = () => this.#disegnaZoom();
    this.foglioElemento = h("div", { class: "foglio carta", hidden: true }, this.#barra, this.#tela.elemento, this.#aiuto);
    // annulla e salva valgono anche con il fuoco nel pannello, non mentre si scrive in un campo
    PittoreCanvas.suImmagine = () => this.#tela.ridisegna();
    this.elemento.addEventListener("keydown", (e) => {
      const t = e.target as HTMLElement;
      if (!this.#storia || !(e.ctrlKey || e.metaKey) || t.matches("input:not([type=checkbox]), textarea")) return;
      const k = e.key.toLowerCase();
      if (k !== "z" && k !== "y" && k !== "s") return;
      e.preventDefault();
      this.comando(k === "s" ? "salva" : k === "y" || e.shiftKey ? "ripeti" : "annulla");
    });
    window.addEventListener("beforeunload", (e) => {
      if (this.#salva?.daSalvare) e.preventDefault();
    });
    document.addEventListener("visibilitychange", () => {
      if (document.hidden && this.#salva?.stato.fase !== "errore") void this.#salva?.salva();
    });
    c.scena.su("modelli", ritarda(() => { if (this.elemento.isConnected && this.#storia) void this.#leggiModelli(); }, 200));
  }

  // ---- pannello -------------------------------------------------------------------------------------
  mostra(): void {
    this.foglioElemento.hidden = !this.#storia;
    if (this.#storia) {
      // nel frattempo una lente può essere stata cambiata nel suo pannello
      const colorate = this.foglio()!.finestre.filter((z) => z.lente);
      if (colorate.length) this.#finestre.dimenticaLenti();
      for (const z of colorate) this.#fatti.delete(z.id);
      this.#aggiornaTutto();
      return;
    }
    this.#disegna();
    if (!this.#serie && !this.#carica) void this.#elenco();
  }
  nascondi(): void {
    this.foglioElemento.hidden = true;
    if (this.#salva?.stato.fase !== "errore") void this.#salva?.salva();
    this.#fermaCalcoli();
  }
  /** Messaggio dell'app o scelta dall'elenco. */
  async apriTavola(id: string): Promise<void> {
    if (!(await this.#lascia())) return;
    this.#carica = true;
    this.#errore = null;
    this.#disegna();
    try {
      const t = await apiCarta.tavola(id);
      this.#mettiTavola(t);
    } catch (e) {
      this.#errore = `Tavola non aperta: ${messaggioErrore(e)}`;
    } finally {
      this.#carica = false;
      this.#disegna();
    }
  }
  #mettiTavola(t: Tavola): void {
    const f = leggiFoglio(t.foglio);
    if (!f) throw new Error("questa tavola è stata fatta con una versione più nuova di AURA.");
    this.#salva?.chiudi();
    this.#fermaCalcoli();
    this.#tavola = t;
    this.#storia = new Storia(f);
    this.#contorno = { ...(t.contorno as Contorno | undefined) };
    this.#disegni.clear();
    this.#segnalazioni = [];
    this.#tela.scelti = new Set();
    this.#tela.dentro = null;
    this.#tela.usa("scegli");
    this.#salva = new Salvataggio(t, f, (d) => apiCarta.salvaTavola(t.id, d as unknown as Record<string, unknown>), (s, x) => this.#suStato(s, x));
    this.foglioElemento.hidden = !this.elemento.isConnected;
    this.#disegnaStato();
    this.#aggiornaTutto();
    this.#tela.adatta();
    void this.#contornoAltro(t.id);
    // gli stessi caratteri del PDF: i testi vanno a capo nello stesso punto
    void import("../dati/foglio_pdf").then((m) => m.caricaCaratteri()).then(() => this.#tela.ridisegna())
      .catch(() => avviso("I caratteri delle tavole non si sono caricati: sullo schermo i testi possono essere un po' diversi dal PDF."));
    void this.#leggiModelli();
  }
  /** Cartigli, lenti e segnalazioni: se uno manca il foglio si usa lo stesso, e si dice che cosa manca. */
  async #contornoAltro(id: string): Promise<void> {
    const [cartigli, lenti, segnalazioni] = await Promise.allSettled([apiCarta.cartigli(), apiCarta.lenti(this.c.sede), apiCarta.segnalazioni(id)]);
    if (this.#tavola?.id !== id) return;
    if (cartigli.status === "fulfilled") this.#cartigli = cartigli.value;
    if (lenti.status === "fulfilled") this.#lenti = lenti.value;
    if (segnalazioni.status === "fulfilled") this.#segnalazioni = segnalazioni.value;
    const manca = [cartigli.status === "rejected" && "i cartigli", lenti.status === "rejected" && "le lenti", segnalazioni.status === "rejected" && "le segnalazioni"]
      .filter(Boolean);
    if (manca.length) avviso(`Non si leggono ${manca.join(", ")}: il resto del foglio funziona.`);
    this.#aggiornaTutto();
  }
  /** Prima di cambiare tavola: ciò che manca si salva; se non riesce si chiede. */
  async #lascia(): Promise<boolean> {
    const s = this.#salva;
    if (!s?.daSalvare || (await s.salva())) return true;
    return new Promise((f) => {
      dialogo("Modifiche non salvate", [h("p", null, "Le ultime modifiche di questa tavola non sono state salvate. Se la lasci adesso si perdono.")], (c) => [
        pulsante({ testo: "Resta qui", tipo: "pieno", su: () => { c(); f(false); } }),
        pulsante({ testo: "Lasciala senza salvare", tipo: "testo", su: () => { c(); f(true); } }),
      ]);
    });
  }
  async #chiudiTavola(): Promise<void> {
    if (!(await this.#lascia())) return;
    this.#salva?.chiudi();
    this.#fermaCalcoli();
    this.#salva = null;
    this.#storia = null;
    this.#tavola = null;
    this.#disegni.clear();
    this.foglioElemento.hidden = true;
    this.#disegna();
    void this.#elenco();
  }

  // ---- elenco delle tavole ----------------------------------------------------------------------------
  async #elenco(): Promise<void> {
    const giro = ++this.#giro;
    this.#carica = true;
    this.#errore = null;
    this.#disegna();
    try {
      const serie = await apiCarta.serie(this.c.sede);
      const scelta = serie.find((s) => s.id === this.#serieScelta)?.id ?? serie[0]?.id ?? null;
      const tavole = scelta ? await apiCarta.tavole(scelta) : [];
      if (giro !== this.#giro) return;
      this.#serie = serie;
      this.#serieScelta = scelta;
      this.#tavole = tavole;
    } catch (e) {
      if (giro === this.#giro) this.#errore = `Tavole non lette: ${messaggioErrore(e)}`;
    } finally {
      if (giro === this.#giro) {
        this.#carica = false;
        this.#disegna();
      }
    }
  }
  #disegnaElenco(): void {
    const scrive = this.c.puoScrivere();
    sostituisci(this.elemento,
      this.#errore && h("p", { class: "errore-riga", role: "alert" }, h("span", null, this.#errore), pulsante({ testo: "Riprova", tipo: "testo", su: () => void this.#elenco() })),
      this.#carica && h("p", { class: "nota", role: "status" }, "Leggo le tavole…"),
      !!this.#serie?.length && campo("Serie", scelta(this.#serie.map((s) => ({ valore: s.id, testo: s.codice ? `${s.codice} – ${s.titolo}` : s.titolo })),
        this.#serieScelta ?? "", (v) => { this.#serieScelta = v; this.#tavole = null; void this.#elenco(); })),
      this.#tavole && (this.#tavole.length
        ? h("ul", { class: "elenco" }, this.#tavole.map((t) => h("li", null, h("button", { type: "button", class: "voce", onclick: () => void this.apriTavola(t.id) },
            h("span", { class: "forte" }, `${t.numero} ${t.titolo}`.trim()), t.formato && h("span", { class: "nota" }, t.formato)))))
        : !this.#carica && h("p", { class: "vuoto" }, "Non ci sono ancora tavole.")),
      scrive && !this.#carica && !this.#errore && pulsante({ testo: "Nuova tavola", icona: "piu", tipo: "pieno", guida: "carta-nuova", su: () => this.nuovaTavola() }),
      h("p", { class: "nota" }, "Un foglio con piante, prospetti, sezioni e assonometrie del modello, ognuno nella sua scala, con quote, annotazioni e cartiglio."));
  }
  /** Chiede serie e titolo e crea la tavola; [foglio] se si arriva dal pannello «Tavole» o da «Salva come copia». */
  nuovaTavola(foglio: Foglio | null = null, titolo = ""): void {
    const mostra = async () => {
      if (!this.#serie) this.#serie = await apiCarta.serie(this.c.sede);
      const serie = this.#serie;
      const t = h("input", { type: "text", maxlength: "255", value: titolo, autofocus: true });
      const quale = h("select", { onchange: () => (nuova.hidden = quale.value !== "") },
        serie.map((s) => h("option", { value: s.id }, s.codice ? `${s.codice} – ${s.titolo}` : s.titolo)), h("option", { value: "" }, "Una serie nuova…"));
      quale.value = this.#tavola?.serie_id ?? this.#serieScelta ?? serie[0]?.id ?? "";
      if (quale.selectedIndex < 0) quale.value = "";
      const ts = h("input", { type: "text", maxlength: "255" });
      const nuova = campo("Titolo della serie", ts);
      nuova.hidden = quale.value !== "";
      const crea = async (chiudi: () => void, b: HTMLButtonElement) => {
        if (!t.value.trim()) return t.focus();
        if (!quale.value && !ts.value.trim()) return ts.focus();
        if (!quale.value && this.c.sede == null) return avviso("Scegli prima una sede: le serie di tavole sono di una sede.", "errore");
        b.disabled = true;
        try {
          const s = quale.value || (await apiCarta.creaSerie({ titolo: ts.value.trim(), sede_id: this.c.sede })).id;
          // il foglio vuoto lo fa il server, con il cartiglio della serie
          const cartiglio = serie.find((q) => q.id === s)?.cartiglio_id ?? null;
          const x = await apiCarta.creaTavola(s, { titolo: t.value.trim(), ...(foglio ? { foglio: { ...foglio, cartiglio: foglio.cartiglio ?? cartiglio } } : {}) });
          chiudi();
          this.#serie = null;
          this.#serieScelta = s;
          if (x.foglio) this.#mettiTavola(x);
          else await this.apriTavola(x.id);
        } catch (e) {
          b.disabled = false;
          avviso(`Tavola non creata: ${messaggioErrore(e)}`, "errore");
        }
      };
      dialogo("Nuova tavola", [campo("Titolo", t), campo("Serie", quale), nuova], (c) => {
        const b = pulsante({ testo: "Crea", tipo: "pieno", su: () => void crea(c, b) });
        return [pulsante({ testo: "Annulla", tipo: "testo", su: c }), b];
      });
    };
    void this.#lascia().then((ok) => (ok ? mostra() : undefined)).catch((e) => avviso(messaggioErrore(e), "errore"));
  }

  // ---- ospite della tela --------------------------------------------------------------------------------
  foglio(): Foglio | null {
    return this.#storia?.foglio ?? null;
  }
  modificabile(): boolean {
    return this.c.puoScrivere() && this.#salva?.stato.fase !== "conflitto";
  }
  disegno(f: Finestra): DisegnoFinestra | null {
    return this.#disegni.get(f.id) ?? null;
  }
  stato(f: Finestra): { testo: string; errore: boolean } | null {
    const l = this.#lavori.get(f.id);
    return l ? { testo: l.errore ?? l.testo, errore: !!l.errore } : null;
  }
  /** Le regole per le legende vengono dal server; per una lente appena messa, dall'elenco che c'è già qui. */
  contorno(): Contorno {
    const usate = new Set(this.foglio()?.annotazioni.flatMap((a) => (a.tipo === "legenda" ? [a.lente] : [])));
    const mancano = this.#lenti.filter((l) => usate.has(l.id) && l.dati?.regole && !this.#contorno.lenti?.[l.id]);
    if (!mancano.length) return this.#contorno;
    const lenti = Object.fromEntries(mancano.map((l) => [l.id, { titolo: l.titolo, regole: l.dati!.regole!.filter((r) => !r.spenta && r.opacita !== 0) }]));
    return { ...this.#contorno, lenti: { ...lenti, ...this.#contorno.lenti } };
  }
  segnalazioni(): { id: string; numero: number; x: number; y: number }[] {
    const messe = new Set(this.foglio()?.annotazioni.flatMap((a) => (a.tipo === "segnalazione" ? [a.segnalazione] : [])));
    return this.#segnalazioni.flatMap((s) => (s.tavola && !messe.has(s.id) ? [{ id: s.id, numero: s.numero, x: s.tavola.x, y: s.tavola.y }] : []));
  }
  cambia(f: Foglio, unione?: string): void {
    if (!this.#storia || !this.modificabile()) return;
    if (!this.#storia.applica(f, unione ?? null)) return;
    this.#dopoCambio(!unione);
  }
  fineCambio(): void {
    this.#storia?.chiudi();
    this.#disegna();
  }
  sceltaCambiata(): void {
    this.#aiutoStrumento();
    this.#disegna();
    this.#disegnaBarra();
  }
  #dopoCambio(pannello: boolean): void {
    const f = this.foglio()!;
    this.#salva?.segna({ foglio: f });
    this.#calcolaMancanti();
    this.#tela.ridisegna();
    if (pannello) this.#disegna();
    this.#disegnaBarra();
  }
  comando(c: Parameters<Ospite["comando"]>[0]): void {
    const s = this.#storia;
    const f = this.foglio();
    if (!s || !f) return;
    const scelti = this.#tela.scelti;
    switch (c) {
      case "annulla": case "ripeti":
        if (!this.modificabile() || !(c === "annulla" ? s.annulla() : s.ripeti())) return;
        this.#pulisciScelta();
        return this.#dopoCambio(true);
      case "copia": case "taglia": case "duplica": {
        if (!scelti.size) return;
        const a = copia(f, scelti);
        if (!a.finestre.length && !a.annotazioni.length) return;
        if (c === "duplica") return this.#incolla(a, 10);
        appunti = JSON.stringify(a);
        try {
          sessionStorage.setItem(APPUNTI, appunti);
        } catch {
          /* troppo grande: resta in memoria */
        }
        if (c === "taglia") return this.comando("togli");
        return avviso(`${plurale(a.finestre.length + a.annotazioni.length, "oggetto copiato", "oggetti copiati")}: si può incollare anche su un'altra tavola.`);
      }
      case "incolla": {
        const a = leggiAppunti(appunti ?? leggiSessione() ?? "");
        if (!a) return avviso("Non c'è niente da incollare: copia prima una finestra o un'annotazione.");
        const qui = a.finestre.some((z) => f.finestre.some((q) => q.x === z.x && q.y === z.y)) || a.annotazioni.some((z) => f.annotazioni.some((q) => q.id === z.id));
        return this.#incolla(a, qui ? 10 : 0);
      }
      case "togli":
        if (!scelti.size) return;
        this.#tela.scelti = new Set();
        this.#tela.dentro = null;
        return this.cambia(togli(f, scelti));
      case "tutto":
        this.#tela.scelti = new Set([...f.finestre, ...f.annotazioni].map((x) => x.id));
        this.#tela.ridisegna();
        return this.sceltaCambiata();
      case "salva":
        void this.#salva?.salva();
    }
  }
  #incolla(a: ReturnType<typeof copia>, passo: number): void {
    const r = incolla(this.foglio()!, a, passo, passo);
    this.#tela.dentro = null;
    this.#tela.scelti = r.ids;
    this.cambia(r.foglio);
    this.sceltaCambiata();
  }
  #pulisciScelta(): void {
    const f = this.foglio()!;
    const ci = new Set([...f.finestre, ...f.annotazioni].map((x) => x.id));
    this.#tela.scelti = new Set([...this.#tela.scelti].filter((x) => ci.has(x)));
    if (this.#tela.dentro && !ci.has(this.#tela.dentro)) this.#tela.dentro = null;
  }
  #scelta(): { finestra: Finestra | null; annotazione: Annotazione | null } {
    const f = this.foglio();
    const [id] = this.#tela.scelti;
    if (!f || this.#tela.scelti.size !== 1) return { finestra: null, annotazione: null };
    return { finestra: f.finestre.find((z) => z.id === id) ?? null, annotazione: f.annotazioni.find((a) => a.id === id) ?? null };
  }
  #scegli(id: string): void {
    this.#tela.scelti = new Set([id]);
    this.#tela.ridisegna();
    this.sceltaCambiata();
  }

  /** Esc premuto fuori dal foglio: lascia lo strumento o la finestra in cui si è entrati. Dice se c'era qualcosa da lasciare. */
  esci(): boolean {
    if (this.foglioElemento.hidden || (this.#tela.strumento === "scegli" && !this.#tela.dentro)) return false;
    if (this.#tela.strumento !== "scegli") this.#usa("scegli");
    else this.#tela.entra(null);
    this.#tela.fuoco();
    return true;
  }

  // ---- strumenti -----------------------------------------------------------------------------------------
  #usa(s: Strumento): void {
    this.#tela.usa(this.#tela.strumento === s ? "scegli" : s);
    this.sceltaCambiata();
    this.#tela.fuoco();
  }
  #aiutoStrumento(): void {
    const s = this.#tela.strumento;
    const testo = s === "sezione" ? "Tocca su una pianta i due estremi della sezione: la freccia mostra dove si guarda. Maiusc la tiene diritta."
      : s === "dettaglio" ? "Trascina su una finestra il rettangolo da ingrandire."
        : s !== "scegli" ? STRUMENTI.find((x) => x.id === s)!.aiuto
          : this.#tela.dentro ? "Sei dentro la finestra: trascina per spostare il disegno, Ctrl e rotella per la scala. Esc per uscire." : "";
    this.#aiuto.textContent = testo;
    this.#aiuto.hidden = !testo;
  }
  fatto(s: Strumento, p: Vec2[], z: Finestra | null): void {
    const f = this.foglio();
    if (!f) return;
    if (!p.length) return avviso(s === "sezione" ? "Tocca una pianta già disegnata: la sezione si traccia lì." : "Tocca una finestra già disegnata.");
    const resta = s === "quota";
    if (!resta) this.#tela.usa("scegli");
    const metti = (a: Annotazione) => {
      this.#tela.scelti = new Set([a.id]);
      this.cambia(aggiungiAnnotazione(f, a));
      this.sceltaCambiata();
    };
    const id = nuovoId();
    const [x, y] = p[0];
    switch (s) {
      case "testo":
        metti({ id, tipo: "testo", x, y, testo: "Testo", alto: 3.5 });
        return this.#focusCampo("testo");
      case "linea": case "freccia": return metti({ id, tipo: s, punti: p });
      case "rettangolo": case "nuvola": {
        const r = daPunti(p[0], p[1]);
        if (r.larga < 2 || r.alta < 2) return avviso("Troppo piccolo: trascina da un angolo all'altro.");
        return metti({ id, tipo: s, ...r });
      }
      case "nord": return metti({ id, tipo: "nord", x, y, angolo: 0, alto: 20 });
      case "scala_grafica": {
        const di = this.#scelta().finestra ?? f.finestre.find((q) => q.soggetto.tipo !== "vuota");
        if (!di) return avviso("Prima serve una finestra: la scala grafica segue la sua scala.");
        return metti({ id, tipo: "scala_grafica", x, y, finestra: di.id });
      }
      case "legenda": {
        const lente = this.#scelta().finestra?.lente ?? f.finestre.find((q) => q.lente)?.lente ?? this.#lenti[0]?.id;
        if (!lente) return avviso("Non ci sono lenti: creane una nel pannello «Lenti».");
        return metti({ id, tipo: "legenda", x, y, larga: 60, lente });
      }
      case "segnalazione": return this.#nuovaSegnalazione(p[0]);
      case "quota": {
        if (!z) return;
        const q = { id, a: p[0], b: p[1], distanza: distanzaQuota(p[0], p[1], p[2]) };
        return this.cambia(conFinestra(f, z.id, { quote: [...z.quote, q] }));
      }
      case "sezione": return z ? void this.#nuovaSezione(z, p[0], p[1]) : undefined;
      case "dettaglio": return z ? this.#nuovoDettaglio(z, p[0], p[1]) : undefined;
    }
  }
  #focusCampo(k: string): void {
    requestAnimationFrame(() => {
      const c = this.elemento.querySelector<HTMLInputElement>(`[data-k="${k}"]`);
      c?.focus();
      c?.select?.();
    });
  }

  // ---- finestre nuove --------------------------------------------------------------------------------------
  #versioni(): string[] {
    const aperte = [...this.c.scena.modelli.keys()];
    if (aperte.length) return aperte;
    const altre = this.foglio()?.finestre.flatMap((z) => z.versioni) ?? [];
    return altre.length ? [...new Set(altre)] : this.c.versioni.map((v) => v.id);
  }
  async #leggiModelli(): Promise<void> {
    const ids = new Set([...this.#versioni(), ...(this.foglio()?.finestre.flatMap((z) => z.versioni) ?? [])]);
    const mancano = [...ids].filter((id) => !this.#modelli.has(id));
    for (const [id, m] of this.c.scena.modelli) this.#modelli.set(id, m);
    if (!mancano.length) return;
    for (const id of mancano) {
      if (this.#modelli.has(id)) continue;
      try {
        for (const m of await this.#finestre.modelli([id])) this.#modelli.set(m.id, m);
      } catch {
        /* lo dice la finestra che lo usa */
      }
    }
    this.#disegna();
  }
  #ingombro(versioni: string[]): Riquadro | null {
    return riquadroModelli(versioni.flatMap((v) => this.#modelli.get(v) ?? []));
  }
  #piani(versioni: string[]): { chiave: string; nome: string; quota: number }[] {
    const r = new Map<string, { chiave: string; nome: string; quota: number }>();
    for (const v of versioni) {
      for (const p of this.#modelli.get(v)?.piani ?? []) {
        if (p.quota == null) continue;
        const k = `${p.nome}|${p.quota.toFixed(2)}`;
        if (!r.has(k)) r.set(k, { chiave: k, nome: p.nome, quota: p.quota });
      }
    }
    return [...r.values()].sort((a, b) => a.quota - b.quota);
  }
  /** Disegna, sceglie la scala che ci sta e mette la finestra in un posto libero. */
  async #nuovaFinestra(soggetto: Soggetto, altro: Partial<Finestra> = {}, segni: (z: Finestra) => Annotazione[] = () => []): Promise<void> {
    const f = this.foglio();
    if (!f) return;
    const a = areaUtile(f.carta);
    const z = finestraNuova(soggetto, altro.versioni ?? this.#versioni(), { x: 0, y: 0, larga: 100, alta: 70 }, altro);
    if (soggetto.tipo !== "vuota" && !z.versioni.length) return avviso("Apri prima un modello, o scegline uno nella scheda Modelli.", "errore");
    const stop = new AbortController();
    this.#aiuto.hidden = false;
    const annulla = pulsante({ testo: "Annulla", tipo: "testo", su: () => stop.abort() });
    const testo = h("span", null, "Preparo il disegno…");
    sostituisci(this.#aiuto, testo, annulla);
    try {
      const d = await calcola(z, (t, q) => (testo.textContent = q === undefined ? t : `${t} ${Math.round(q * 100)}%`), stop.signal);
      const ora = this.foglio();
      if (!ora || this.#tavola === null) return;
      if (soggetto.tipo !== "vuota") {
        const q = d.riquadro;
        const quanto = ora.finestre.length ? 0.45 : 0.62;
        const misure = (scala: number) => ({ scala, larga: Math.min(a.larga - 10, Math.max(30, Math.ceil(((q[2] - q[0]) * 1000) / scala + 14))),
          alta: Math.min(a.alta - 18, Math.max(20, Math.ceil(((q[3] - q[1]) * 1000) / scala + 14))) });
        // se così grande non ci sta si prova con le scale dopo
        const prove = scaleDa(altro.scala ?? scalaAdatta(q, a.larga * quanto, a.alta * quanto)).map(misure);
        Object.assign(z, prove.find((m) => postoLibero(ora, m.larga, m.alta + 8, this.#occupato())) ?? prove[0]);
      }
      const { x, y } = postoComunque(ora, z.larga, z.alta + 8, this.#occupato());
      Object.assign(z, { x, y });
      this.#disegni.set(z.id, d);
      this.#tela.dentro = null;
      this.#tela.scelti = new Set([z.id]);
      this.cambia(aggiungiAnnotazione(aggiungiFinestra(ora, z), ...segni(z)));
    } catch (e) {
      if (!interrotto(e)) avviso(`Finestra non creata: ${messaggioErrore(e)}`, "errore");
    } finally {
      this.sceltaCambiata();
    }
  }
  #occupato(): { larga: number; alta: number } {
    return ingombroCartiglio(this.#contorno.cartiglio ?? CARTIGLIO_AURA);
  }
  #lettera(): string {
    const usate = new Set(this.foglio()?.finestre.flatMap((z) => (z.soggetto.tipo === "sezione" ? [z.soggetto.nome] : [])));
    for (let i = 0; ; i++) {
      const n = String.fromCharCode(65 + (i % 26)).repeat(1 + Math.floor(i / 26));
      const nome = `${n}-${n}`;
      if (!usate.has(nome)) return nome;
    }
  }
  async #nuovaSezione(z: Finestra, a: Vec2, b: Vec2): Promise<void> {
    const d = this.disegno(z);
    const o = d?.origine;
    if (!d || !o || z.soggetto.tipo !== "pianta") return avviso("La sezione si traccia su una pianta.");
    const quota = z.soggetto.quota;
    const ifc = ([x, y]: Vec2): Vec3 => [o[0] + x, o[1] - y, quota];
    const nome = this.#lettera(), lettera = nome.split("-")[0];
    const t = trasformaFinestra(z, d);
    const [p, q] = [t.mm(a), t.mm(b)];
    const l = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
    const u: Vec2 = [(q[0] - p[0]) / l, (q[1] - p[1]) / l], n: Vec2 = [u[1], -u[0]];
    // sulla pianta: due tratti alle estremità con la freccia del verso e la lettera
    const segno = (c: Vec2, verso: 1 | -1): Annotazione[] => [
      { id: nuovoId(), tipo: "linea", punti: [c, [c[0] + u[0] * 8 * verso, c[1] + u[1] * 8 * verso]] },
      { id: nuovoId(), tipo: "freccia", punti: [c, [c[0] + n[0] * 7, c[1] + n[1] * 7]] },
      { id: nuovoId(), tipo: "testo", x: c[0] - u[0] * 5 * verso - 1.3, y: c[1] - u[1] * 5 * verso + 1.8, testo: lettera, alto: 4, grassetto: true },
    ];
    const b3 = this.#ingombro(z.versioni);
    const fondo = b3 ? Math.ceil(Math.hypot(b3[3] - b3[0], b3[4] - b3[1])) : 50;
    await this.#nuovaFinestra({ tipo: "sezione", nome, da: ifc(a), a: ifc(b), profondita: fondo, altezza: null },
      { versioni: z.versioni, classi_spente: z.classi_spente, lente: z.lente }, () => [...segno(p, 1), ...segno(q, -1)]);
  }
  /** Una finestra sullo stesso disegno, più grande, e il rettangolo che dice da dove viene. */
  #nuovoDettaglio(z: Finestra, a: Vec2, b: Vec2): void {
    const f = this.foglio()!;
    const r = daPunti(a, b);
    if (r.larga < 3 || r.alta < 3) return avviso("Rettangolo troppo piccolo: trascina da un angolo all'altro.");
    const utile = areaUtile(f.carta);
    const massimo = Math.min(5, (utile.larga * 0.7) / r.larga, (utile.alta * 0.7) / r.alta);
    const prove = scaleDa(SCALE_FINESTRA.find((s) => s >= z.scala / massimo) ?? z.scala).filter((s, i) => !i || s < z.scala)
      .map((s) => ({ scala: s, larga: Math.max(10, (r.larga * z.scala) / s), alta: Math.max(10, (r.alta * z.scala) / s) }));
    const m = prove.find((q) => postoLibero(f, q.larga, q.alta + 8, this.#occupato())) ?? prove[0];
    const nome = String(1 + f.finestre.filter((q) => /^Dettaglio \d+/.test(q.titolo)).length);
    const { x, y } = postoComunque(f, m.larga, m.alta + 8, this.#occupato());
    const nuova: Finestra = {
      ...structuredClone(z), id: nuovoId(), quote: [], x, y, ...m, cornice: true, bloccata: false, titolo: `Dettaglio ${nome}`,
      centro: trasformaFinestra(z, this.disegno(z)).metri([r.x + r.larga / 2, r.y + r.alta / 2]),
    };
    const d = this.disegno(z);
    if (d) this.#disegni.set(nuova.id, d);
    this.#tela.scelti = new Set([nuova.id]);
    this.cambia(aggiungiAnnotazione(aggiungiFinestra(f, nuova), { id: nuovoId(), tipo: "rettangolo", ...r },
      { id: nuovoId(), tipo: "testo", x: r.x + r.larga + 1.5, y: r.y + 3.5, testo: nome, alto: 3.5, grassetto: true }));
    this.sceltaCambiata();
  }
  /** Dal pannello «Tavole»: la pianta o il prospetto che si sta guardando diventa una finestra. */
  daTavole(s: Soggetto, o: { formato: string; scala: number; titolo: string; nascoste: boolean; spente: string[]; quote: { a: Vec2; b: Vec2; distanza: number }[] }): void {
    const f = foglioNuovo(carta(o.formato));
    const a = areaUtile(f.carta);
    const z = finestraNuova(s, [...this.c.scena.modelli.keys()], { x: a.x + 5, y: a.y + 5, larga: a.larga - 10, alta: a.alta - 75 },
      { scala: o.scala, titolo: o.titolo, nascoste: o.nascoste, classi_spente: o.spente, quote: o.quote.map((q) => ({ id: nuovoId(), a: q.a, b: q.b, distanza: q.distanza })) });
    if (this.#storia && this.modificabile()) {
      dialogo("Porta nello spazio carta", [h("p", null, `C'è già aperta la tavola «${this.#tavola!.titolo}».`)], (c) => [
        pulsante({ testo: "Aggiungi a questa", tipo: "pieno", su: () => {
          c();
          const ora = this.foglio()!;
          const u = areaUtile(ora.carta);
          Object.assign(z, postoComunque(ora, Math.min(z.larga, u.larga * 0.5), Math.min(z.alta, u.alta * 0.5), this.#occupato()));
          this.#tela.scelti = new Set([z.id]);
          this.cambia(aggiungiFinestra(ora, z));
          this.sceltaCambiata();
        } }),
        pulsante({ testo: "Tavola nuova", tipo: "tonale", su: () => { c(); this.nuovaTavola(aggiungiFinestra(f, z), o.titolo); } }),
      ]);
    } else this.nuovaTavola(aggiungiFinestra(f, z), o.titolo);
  }

  // ---- calcolo dei disegni -----------------------------------------------------------------------------------
  #calcolaMancanti(): void {
    const f = this.foglio();
    if (!f) return;
    const ci = new Set(f.finestre.map((z) => z.id));
    for (const [id, l] of this.#lavori) {
      if (ci.has(id)) continue;
      l.stop?.abort();
      this.#lavori.delete(id);
    }
    for (const id of this.#disegni.keys()) if (!ci.has(id)) this.#disegni.delete(id);
    if (!this.elemento.isConnected) return;
    for (const z of f.finestre) {
      const pronto = this.#finestre.pronto(z);
      const chiave = `${chiaveDisegno(z)}|${z.nascoste}`;
      const l = this.#lavori.get(z.id);
      if (pronto) {
        l?.stop?.abort();
        this.#lavori.delete(z.id);
        this.#disegni.set(z.id, pronto);
        this.#fatti.set(z.id, chiave);
        continue;
      }
      if (!l && this.#disegni.has(z.id) && [chiave, `${chiaveDisegno(z)}|true`].includes(this.#fatti.get(z.id) ?? "")) continue;
      if (l?.chiave === chiave) continue; // in corso, o già fallito: si riprova a mano
      l?.stop?.abort();
      void this.#calcolaUna(z, chiave);
    }
    this.#occupata();
  }
  async #calcolaUna(z: Finestra, chiave: string): Promise<void> {
    const l: Lavoro = { chiave, testo: "In attesa…", errore: null, stop: new AbortController() };
    this.#lavori.set(z.id, l);
    this.#occupata();
    const mio = () => this.#lavori.get(z.id) === l;
    try {
      const d = await calcola(z, (t, q) => {
        const nuovo = q === undefined ? t : `${t} ${Math.round(q * 100)}%`;
        if (nuovo === l.testo) return;
        l.testo = nuovo;
        if (mio()) this.#segni();
      }, l.stop!.signal);
      if (!mio()) return;
      this.#disegni.set(z.id, d);
      this.#fatti.set(z.id, chiave);
      this.#lavori.delete(z.id);
    } catch (e) {
      if (!mio() || interrotto(e)) return;
      l.errore = messaggioErrore(e);
      l.stop = null;
      this.#disegni.delete(z.id);
      this.#disegna();
    }
    this.#occupata();
    this.#tela.ridisegna();
  }
  /** Chi non vede la tela sa che si sta ancora disegnando. */
  #occupata(): void {
    this.foglioElemento.setAttribute("aria-busy", String([...this.#lavori.values()].some((l) => l.stop)));
  }
  #segni = ritarda(() => this.#tela.ridisegna(), 120);
  #fermaCalcoli(): void {
    for (const l of this.#lavori.values()) l.stop?.abort();
    this.#lavori.clear();
    this.#occupata();
  }
  #riprova(id: string): void {
    this.#lavori.delete(id);
    this.#calcolaMancanti();
    this.#disegna();
  }

  // ---- salvataggio --------------------------------------------------------------------------------------------
  /** Condivisa, in verifica o approvata: chi cambia il foglio deve saperlo prima. */
  get #approvazioneAPerdere(): boolean {
    return this.c.puoScrivere() && ["condivisa", "in_verifica", "approvata"].includes(this.#tavola?.stato ?? "");
  }
  #suStato(s: StatoSalvataggio, t: Tavola | null): void {
    if (t?.stato && this.#tavola && t.stato !== this.#tavola.stato) {
      if (this.#approvazioneAPerdere) avviso(`La serie è cambiata: non è più «${this.#tavola.stato_nome}» e va rimandata in verifica.`);
      Object.assign(this.#tavola, { stato: t.stato, stato_nome: t.stato_nome });
      this.#disegna();
    }
    if (t?.contorno) {
      this.#contorno = { ...this.#contorno, ...(t.contorno as Contorno) };
      this.#tela.ridisegna();
    }
    this.#disegnaStato();
    if (this.#tavola) invia({ tipo: "tavola", id: this.#tavola.id, salvata: s.fase === "salvata" });
    if (s.fase === "conflitto") this.#conflitto();
  }
  #disegnaStato(): void {
    const s = this.#salva?.stato;
    if (!s) return;
    const testi: Record<StatoSalvataggio["fase"], string> = {
      salvata: this.c.puoScrivere() ? "Salvata" : "Sola lettura", da_salvare: "Da salvare", salvo: "Salvo…", errore: "Non salvata", conflitto: "Cambiata da altri",
    };
    this.#stato.className = `carta-stato ${s.fase}`;
    this.#stato.title = s.fase === "salvata" && s.quando ? `Salvata alle ${s.quando.toLocaleTimeString("it-IT")}` : s.fase === "errore" ? s.motivo : "";
    sostituisci(this.#stato, testi[s.fase],
      s.fase === "errore" && pulsante({ testo: "Riprova", tipo: "testo", titolo: s.motivo, su: () => void this.#salva?.salva() }),
      s.fase === "conflitto" && pulsante({ testo: "Decidi", tipo: "testo", su: () => this.#conflitto() }));
    if (s.fase === "errore") avviso(`Tavola non salvata: ${s.motivo}`, "errore");
  }
  #conflitto(): void {
    const t = this.#tavola!;
    const mio = this.#salva!.ora;
    if (document.querySelector("dialog[open]")) return;
    dialogo("Qualcun altro ha modificato la tavola", [
      h("p", null, "Mentre lavoravi, un'altra persona ha salvato questa tavola. Le tue modifiche non sono state salvate e non hanno cancellato le sue."),
    ], (c) => [
      pulsante({ testo: "Ricarica", titolo: "Prendi la versione dell'altra persona e perdi le tue ultime modifiche", tipo: "testo", su: () => {
        c();
        this.#salva?.chiudi();
        this.#salva = null;
        void this.apriTavola(t.id);
      } }),
      pulsante({ testo: "Salva come copia", tipo: "pieno", su: () => {
        c();
        void (async () => {
          try {
            const serie = t.serie_id ?? this.#serieScelta;
            if (!serie) throw new Error("non si sa in quale serie metterla.");
            const x = await apiCarta.creaTavola(serie, { titolo: `${mio.titolo} (copia)`, foglio: mio.foglio });
            this.#salva?.chiudi();
            this.#salva = null;
            if (x.foglio) this.#mettiTavola(x);
            else await this.apriTavola(x.id);
            avviso(`Le tue modifiche sono nella tavola nuova «${x.titolo}».`);
          } catch (e) {
            avviso(`Copia non creata: ${messaggioErrore(e)}`, "errore");
          }
        })();
      } }),
    ]);
  }

  // ---- segnalazioni ---------------------------------------------------------------------------------------------
  #nuovaSegnalazione([x, y]: Vec2): void {
    const t = h("input", { type: "text", maxlength: "500", autofocus: true });
    const d = h("textarea", { rows: "4", maxlength: "20000" });
    const f = this.foglio()!;
    const manda = async (chiudi: () => void, b: HTMLButtonElement) => {
      if (!t.value.trim()) return t.focus();
      b.disabled = true;
      try {
        const z = f.finestre.toReversed().find((q) => x >= q.x && x <= q.x + q.larga && y >= q.y && y <= q.y + q.alta);
        const s = await apiCarta.creaSegnalazione({
          titolo: t.value.trim(), descrizione: d.value.trim() || null, sede_id: this.c.sede == null ? null : Number(this.c.sede),
          versioni: z?.versioni ?? [], tavola: { tavola_id: this.#tavola!.id, x, y },
        });
        chiudi();
        this.#segnalazioni.push({ ...s, tavola: { tavola_id: this.#tavola!.id, x, y } });
        this.cambia(aggiungiAnnotazione(this.foglio()!, { id: nuovoId(), tipo: "segnalazione", x, y, segnalazione: s.id, numero: s.numero }));
        avviso(`Segnalazione n. ${s.numero} creata: è anche in «Cantiere e BCF».`);
      } catch (e) {
        b.disabled = false;
        avviso(`Segnalazione non creata: ${messaggioErrore(e)}`, "errore");
      }
    };
    dialogo("Nuova segnalazione sulla tavola", [campo("Titolo", t), campo("Descrizione", d)], (c) => {
      const b = pulsante({ testo: "Crea", tipo: "pieno", su: () => void manda(c, b) });
      return [pulsante({ testo: "Annulla", tipo: "testo", su: c }), b];
    });
  }
  apriSegnalazione(id: string): void {
    const s = this.#segnalazioni.find((q) => q.id === id);
    if (!s) return avviso("Questa segnalazione è stata eliminata o non si può leggere.");
    dialogo(`Segnalazione n. ${s.numero}`, [h("p", { class: "forte" }, s.titolo), h("p", null, s.descrizione || "Senza descrizione."), h("p", { class: "nota" }, `Stato: ${s.stato}`)],
      (c) => [pulsante({ testo: "Chiudi", tipo: "pieno", su: c })]);
  }

  // ---- stampa ----------------------------------------------------------------------------------------------------
  #anteprima(si: boolean): void {
    this.#tela.anteprima = si;
    this.#tela.usa("scegli");
    this.#tela.dentro = null;
    this.foglioElemento.classList.toggle("anteprima", si);
    this.sceltaCambiata();
    this.#tela.adatta();
  }
  async #stampa(b: HTMLButtonElement): Promise<void> {
    const f = this.foglio();
    const t = this.#tavola;
    if (!f || !t) return;
    b.disabled = true;
    const testo = b.querySelector("span")!;
    const prima = testo.textContent;
    try {
      const { pdf } = await import("../dati/foglio_pdf");
      const disegni = new Map<string, DisegnoFinestra>();
      for (const [i, z] of f.finestre.entries()) {
        testo.textContent = `Disegno ${i + 1} di ${f.finestre.length}…`;
        disegni.set(z.id, await calcola(z));
      }
      const dati = await pdf([{ foglio: f, disegni, contorno: this.contorno() }], { titolo: `${t.numero} ${t.titolo}`.trim() });
      scaricaFile(`${nomeFile(`${t.numero}_${t.titolo}`)}.pdf`, new Blob([dati as BlobPart], { type: "application/pdf" }));
    } catch (e) {
      avviso(`PDF non creato: ${messaggioErrore(e)}`, "errore");
    } finally {
      testo.textContent = prima;
      b.disabled = false;
    }
  }

  // ---- barra sopra il foglio ----------------------------------------------------------------------------------------
  #disegnaZoom(): void {
    this.#percento.textContent = `${Math.round(this.#tela.ingrandimento * 100)}%`;
  }
  #disegnaBarra(): void {
    const s = this.#storia;
    if (!s) return;
    const mod = this.modificabile();
    const fuoco = this.#barra.contains(document.activeElement) ? (document.activeElement as HTMLElement).dataset.k : undefined;
    const t = this.#tela;
    const b = (k: string, o: Parameters<typeof pulsante>[0]) => {
      const x = pulsante(o);
      x.dataset.k = k;
      return x;
    };
    if (t.anteprima) {
      sostituisci(this.#barra, h("span", { class: "forte" }, "Anteprima di stampa"), h("span", { class: "spazio" }), this.#percento,
        b("esci", { testo: "Esci dall'anteprima", tipo: "tonale", su: () => this.#anteprima(false) }));
    } else {
      sostituisci(this.#barra,
        STRUMENTI.filter((x) => x.id === "scegli" || mod).map((x) => {
          const y = b(x.id, { icona: x.icona, titolo: x.titolo, premuto: t.strumento === x.id, su: () => this.#usa(x.id) });
          return y;
        }),
        mod && b("immagine", { icona: "foto", titolo: "Immagine", su: () => this.#immagine() }),
        mod && h("span", { class: "divisore" }),
        mod && b("annulla", { icona: "annulla", titolo: "Annulla (Ctrl+Z)", disabilitato: !s.annullabile, su: () => this.comando("annulla") }),
        mod && b("ripeti", { icona: "ripeti", titolo: "Ripeti (Ctrl+Y)", disabilitato: !s.ripetibile, su: () => this.comando("ripeti") }),
        mod && b("griglia", { icona: "griglia", titolo: `Griglia di ${t.passo} mm`, premuto: t.griglia, su: () => { t.griglia = !t.griglia; t.ridisegna(); this.#disegnaBarra(); } }),
        mod && b("agganci", { icona: "calamita", titolo: "Aggancio a bordi e mezzerie", premuto: t.oggetti, su: () => { t.oggetti = !t.oggetti; this.#disegnaBarra(); } }),
        h("span", { class: "spazio" }),
        b("meno", { icona: "meno", titolo: "Riduci (−)", su: () => t.zoom(0.8) }), this.#percento, b("piu", { icona: "piu", titolo: "Ingrandisci (+)", su: () => t.zoom(1.25) }),
        this.#stato);
    }
    if (fuoco) this.#barra.querySelector<HTMLElement>(`[data-k="${fuoco}"]`)?.focus();
    this.#disegnaZoom();
  }
  #immagine(): void {
    const i = h("input", { type: "file", accept: "image/png,image/jpeg", onchange: () => {
      const file = i.files?.[0];
      if (!file) return;
      void immaginePronta(file).then(({ dati, larga, alta }) => {
        const f = this.foglio()!;
        const k = Math.min(1, 80 / larga, 60 / alta);
        const [cx, cy] = this.#tela.centro();
        const id = nuovoId();
        this.#tela.scelti = new Set([id]);
        this.cambia(aggiungiAnnotazione(f, { id, tipo: "immagine", x: cx - (larga * k) / 2, y: cy - (alta * k) / 2, larga: larga * k, alta: alta * k, dati }));
        this.sceltaCambiata();
      }).catch((e) => avviso(`Immagine non inserita: ${messaggioErrore(e)}`, "errore"));
    } });
    i.click();
  }

  // ---- pannello di sinistra -------------------------------------------------------------------------------------------
  #aggiornaTutto(): void {
    this.#calcolaMancanti();
    this.#aiutoStrumento();
    this.#disegna();
    this.#disegnaBarra();
    this.#tela.ridisegna();
  }
  #disegna(): void {
    if (!this.elemento.isConnected) return;
    const f = this.foglio();
    if (!f || !this.#tavola) return this.#disegnaElenco();
    const attivo = document.activeElement as HTMLElement | null;
    const fuoco = attivo && this.elemento.contains(attivo) ? attivo.dataset.k ?? attivo.closest<HTMLElement>("[data-k]")?.dataset.k : undefined;
    // mentre si scrive il pannello non si rifà: si perderebbero lettere e cursore
    if (attivo instanceof HTMLTextAreaElement && this.elemento.contains(attivo) && this.#tela.scelti.has(attivo.dataset.di ?? "")) return;
    const giu = this.elemento.scrollTop;
    const mod = this.modificabile();
    const { finestra: z, annotazione: a } = this.#scelta();
    const n = this.#tela.scelti.size;
    sostituisci(this.elemento, this.#testa(mod),
      n > 1 && h("div", { class: "scheda" }, h("p", { class: "forte" }, plurale(n, "oggetto scelto", "oggetti scelti")), this.#azioniScelta(mod, null)),
      z && this.#propFinestra(z, mod), a && this.#propAnnotazione(a, mod),
      mod && this.#sezione("nuova", "Nuova finestra", () => this.#sezNuova(f)),
      this.#sezione("oggetti", `Oggetti del foglio (${f.finestre.length + f.annotazioni.length})`, () => this.#sezOggetti(f)),
      mod && this.#sezione("foglio", "Foglio", () => this.#sezFoglio(f)),
      mod && this.#sezione("cartiglio", "Cartiglio", () => this.#sezCartiglio(f), "carta-cartiglio"),
      mod && this.#sezione("penne", "Penne e colori", () => this.#sezPenne(f)),
      this.#sezStampa());
    this.elemento.scrollTop = giu;
    if (fuoco) this.elemento.querySelector<HTMLElement>(`[data-k="${CSS.escape(fuoco)}"]`)?.focus({ preventScroll: true });
  }
  #sezione(id: string, titolo: string, dentro: () => (Node | false | null | undefined)[], guida?: string): HTMLElement {
    const corpo = h("div", { class: "pila" }, this.#aperte.has(id) ? dentro() : []);
    const d = h("details", { open: this.#aperte.has(id), "data-guida": guida }, h("summary", { "data-k": `sez-${id}` }, titolo), corpo);
    d.addEventListener("toggle", () => {
      if (d.open === this.#aperte.has(id)) return;
      if (d.open) this.#aperte.add(id);
      else this.#aperte.delete(id);
      if (d.open && !corpo.childElementCount) sostituisci(corpo, dentro());
    });
    return d;
  }
  #testa(mod: boolean): HTMLElement {
    const t = this.#tavola!;
    const ora = this.#salva?.ora ?? { numero: t.numero, titolo: t.titolo };
    if (!mod) return h("div", { class: "pila" }, h("h3", null, `${ora.numero} ${ora.titolo}`.trim()), this.#tornaElenco());
    const testo = (k: "numero" | "titolo", etichetta: string, massimo: string) => {
      const i = h("input", { type: "text", value: ora[k], maxlength: massimo, "data-k": `tavola-${k}`, onchange: () => {
        const v = i.value.trim();
        if (!v) return void (i.value = ora[k]);
        this.#salva?.segna({ [k]: v });
        this.#contorno = { ...this.#contorno, valori: { ...this.#contorno.valori, [k]: v } };
        this.#tela.ridisegna();
      } });
      return campo(etichetta, i);
    };
    return h("div", { class: "pila" }, h("div", { class: "numero-titolo" }, testo("numero", "Numero", "40"), testo("titolo", "Titolo", "255")),
      this.#approvazioneAPerdere && h("p", { class: "nota", role: "note" }, `La serie è «${this.#tavola!.stato_nome}»: al primo cambiamento torna «In lavorazione» e va rimandata in verifica.`),
      this.#tornaElenco());
  }
  #tornaElenco(): HTMLElement {
    return h("div", { class: "azioni" }, pulsante({ testo: "Elenco delle tavole", icona: "tavole", tipo: "testo", su: () => void this.#chiudiTavola() }));
  }
  /** Numero con salvataggio alla conferma; un valore senza senso torna quello di prima. */
  #numero(k: string, etichetta: string, valore: number, su: (v: number) => void, o: { min?: number; max?: number; passo?: number; spento?: boolean } = {}): HTMLElement {
    const mostra = String(Math.round(valore * 1000) / 1000);
    const i = h("input", { type: "number", value: mostra, min: o.min, max: o.max, step: o.passo ?? "any", "data-k": k, disabled: o.spento ?? false, onchange: () => {
      const v = Number(i.value);
      if (!i.value || !Number.isFinite(v)) return void (i.value = mostra);
      const x = Math.min(o.max ?? Infinity, Math.max(o.min ?? -Infinity, v));
      i.value = String(x);
      su(x);
    } });
    return campo(etichetta, i);
  }
  #interruttore(k: string, testo: string, acceso: boolean, su: (v: boolean) => void): HTMLElement {
    const x = interruttore(testo, acceso, su);
    x.querySelector("input")!.dataset.k = k;
    return x;
  }
  #azioniScelta(mod: boolean, id: string | null): HTMLElement {
    const f = this.foglio()!;
    return h("div", { class: "azioni" },
      pulsante({ icona: "copia_oggetti", titolo: "Copia (Ctrl+C)", su: () => this.comando("copia") }),
      mod && pulsante({ icona: "duplica", titolo: "Duplica (Ctrl+D)", su: () => this.comando("duplica") }),
      mod && id && pulsante({ icona: "avanti", titolo: "Porta davanti", su: () => this.cambia(ordina(f, id, "primo")) }),
      mod && id && pulsante({ icona: "dietro", titolo: "Porta dietro", su: () => this.cambia(ordina(f, id, "ultimo")) }),
      mod && pulsante({ icona: "cestino", titolo: "Togli (Canc)", su: () => this.comando("togli") }));
  }

  #propFinestra(z: Finestra, mod: boolean): HTMLElement {
    const l = this.#lavori.get(z.id);
    const cambia = (c: Partial<Finestra>) => this.cambia(conFinestra(this.foglio()!, z.id, c));
    const soggetto = (c: object) => cambia({ soggetto: { ...z.soggetto, ...c } as Soggetto });
    const s = z.soggetto;
    const dentro = this.#tela.dentro === z.id;
    const testa = h("div", { class: "scheda-testa" }, h("span", null, titoloFinestra(z) || "Finestra vuota"), h("span", { class: "nota" }, testoScala(z.scala)));
    const errore = l?.errore && h("p", { class: "errore-riga", role: "alert" }, h("span", null, l.errore), pulsante({ testo: "Riprova", tipo: "testo", su: () => this.#riprova(z.id) }));
    if (!mod) return h("div", { class: "scheda" }, testa, errore);
    const chiusa = z.bloccata;
    const scale = [...new Set([...SCALE_FINESTRA, z.scala])].sort((a, b) => a - b);
    const mettiScala = (v: number) => {
      const d = this.disegno(z);
      cambia({ scala: v, centro: z.centro ?? (d ? [(d.riquadro[0] + d.riquadro[2]) / 2, (d.riquadro[1] + d.riquadro[3]) / 2] : null) });
    };
    const scala = scelta([...scale.map((v) => ({ valore: String(v), testo: testoScala(v) })), { valore: "altra", testo: "Altra…" }], String(z.scala), (v) => {
      if (v !== "altra") return mettiScala(Number(v));
      scala.value = String(z.scala);
      chiediNumero("Scala libera", "Un metro vero diviso per…", z.scala, 0.1, 1e6, mettiScala);
    });
    scala.dataset.k = "scala";
    scala.dataset.guida = "carta-scala";
    scala.disabled = chiusa;
    const titolo = h("input", { type: "text", maxlength: "255", value: z.titolo, placeholder: titoloFinestra({ ...z, titolo: "" }), "data-k": "titolo", onchange: () => cambia({ titolo: titolo.value.trim() }) });
    const entra = pulsante({ testo: dentro ? "Esci" : "Entra", titolo: "Sposta il disegno dentro la finestra (doppio clic)", tipo: "tonale", premuto: dentro,
      su: () => { this.#tela.entra(dentro ? null : z.id); this.#tela.fuoco(); } });
    entra.dataset.guida = "carta-entra";
    entra.dataset.k = "entra";
    const piani = s.tipo === "pianta" ? this.#piani(z.versioni) : [];
    const altrePiante = s.tipo === "pianta" && [
      piani.length > 0 && campo("Piano", scelta(piani.map((p) => ({ valore: p.chiave, testo: `${p.nome} (quota ${numero(p.quota, 2)} m)` })),
        piani.find((p) => p.nome === s.piano && Math.abs(p.quota - s.quota) < 0.01)?.chiave ?? "", (v) => {
          const p = piani.find((q) => q.chiave === v);
          if (p) soggetto({ piano: p.nome, quota: p.quota });
        })),
      h("div", { class: "due" }, this.#numero("taglio", "Taglio sul piano (m)", s.taglio, (v) => soggetto({ taglio: v }), { min: -50, max: 50, passo: 0.1 }),
        this.#numero("profondita", "Si vede sotto (m)", s.profondita, (v) => soggetto({ profondita: v }), { min: 0.01, max: 500, passo: 0.1 })),
    ];
    const altreSezioni = s.tipo === "sezione" && [
      h("div", { class: "due" }, campo("Nome", (() => {
        const i = h("input", { type: "text", maxlength: "40", value: s.nome, "data-k": "nome", onchange: () => i.value.trim() && soggetto({ nome: i.value.trim() }) });
        return i;
      })()), this.#numero("profondita", "Si vede dietro (m)", s.profondita, (v) => soggetto({ profondita: v }), { min: 0.01, max: 5000, passo: 1 })),
      h("div", { class: "due" },
        this.#numero("da", "Dalla quota (m)", s.altezza?.[0] ?? this.#ingombro(z.versioni)?.[2] ?? 0, (v) => soggetto({ altezza: [v, Math.max(v + 0.1, s.altezza?.[1] ?? this.#ingombro(z.versioni)?.[5] ?? v + 10)] }), { passo: 0.1 }),
        this.#numero("a", "Alla quota (m)", s.altezza?.[1] ?? this.#ingombro(z.versioni)?.[5] ?? 0, (v) => soggetto({ altezza: [Math.min(v - 0.1, s.altezza?.[0] ?? this.#ingombro(z.versioni)?.[2] ?? v - 10), v] }), { passo: 0.1 })),
      h("div", { class: "azioni" }, pulsante({ testo: "Guarda dall'altra parte", icona: "inverti", tipo: "contorno", su: () => {
        soggetto({ da: s.a, a: s.da });
        avviso("Verso invertito. Le frecce sulla pianta sono annotazioni: vanno girate a mano.");
      } }), s.altezza && pulsante({ testo: "Tutta l'altezza", tipo: "testo", su: () => soggetto({ altezza: null }) })),
    ];
    const azioni = this.#azioniScelta(mod, z.id);
    azioni.prepend(entra);
    return h("div", { class: "scheda pila" }, testa, errore, azioni,
      h("div", { class: "due" }, campo("Scala", scala), this.#numero("ruota", "Ruota (gradi)", z.ruota, (v) => cambia({ ruota: ((v % 360) + 360) % 360 }), { passo: 15, spento: chiusa })),
      campo("Titolo", titolo),
      altrePiante, altreSezioni,
      this.#interruttore("bloccata", "Blocca scala e disegno", z.bloccata, (v) => cambia({ bloccata: v })),
      this.#interruttore("nascoste", "Linee nascoste", z.nascoste, (v) => cambia({ nascoste: v })),
      this.#interruttore("cornice", "Cornice", z.cornice, (v) => cambia({ cornice: v })),
      this.#interruttore("mostra_titolo", "Titolo con la scala", z.mostra_titolo, (v) => cambia({ mostra_titolo: v })),
      s.tipo !== "vuota" && campo("Colori", (() => {
        const voci = [{ valore: "", testo: "Penne del foglio" }, ...this.#lenti.map((x) => ({ valore: x.id, testo: `Lente: ${x.titolo}` }))];
        if (z.lente && !this.#lenti.some((x) => x.id === z.lente)) voci.push({ valore: z.lente, testo: "Lente che non si legge" });
        const x = scelta(voci, z.lente ?? "", (v) => cambia({ lente: v || null }));
        x.dataset.k = "lente";
        return x;
      })()),
      this.#sezione("misure", "Posizione e misure (mm)", () => [
        h("div", { class: "due" }, this.#numero("x", "Da sinistra", z.x, (v) => cambia({ x: v })), this.#numero("y", "Dall'alto", z.y, (v) => cambia({ y: v }))),
        h("div", { class: "due" }, this.#numero("larga", "Larga", z.larga, (v) => cambia({ larga: v }), { min: 5, max: 5000 }), this.#numero("alta", "Alta", z.alta, (v) => cambia({ alta: v }), { min: 5, max: 5000 })),
        pulsante({ testo: "Centra il disegno", tipo: "contorno", disabilitato: chiusa || !z.centro, su: () => cambia({ centro: null }) }),
      ]),
      s.tipo !== "vuota" && this.#sezione("classi", "Classi visibili", () => this.#sezClassi(z, cambia)),
      z.quote.length > 0 && this.#sezione("quote", `Quote (${z.quote.length})`, () => [h("ul", { class: "elenco" }, z.quote.map((q, i) => h("li", null,
        h("span", null, `${numero(Math.hypot(q.b[0] - q.a[0], q.b[1] - q.a[1]), 3)} m`),
        pulsante({ icona: "cestino", titolo: `Togli la quota ${i + 1}`, su: () => cambia({ quote: z.quote.filter((x) => x.id !== q.id) }) }))))]),
      z.versioni.length > 0 && h("p", { class: "nota" }, `Modelli: ${z.versioni.map((v) => this.c.versioni.find((x) => x.id === v)?.titolo).filter(Boolean).join(", ") || numero(z.versioni.length)}`));
  }
  #sezClassi(z: Finestra, cambia: (c: Partial<Finestra>) => void): Node[] {
    const conti = new Map<string, number>();
    for (const v of z.versioni) for (const voce of this.#modelli.get(v)?.voci ?? []) conti.set(voce.classe, (conti.get(voce.classe) ?? 0) + voce.elementi.length);
    if (!conti.size) return [h("p", { class: "nota" }, "Il modello non è ancora aperto.")];
    const spente = new Set(z.classi_spente.map(chiaveClasse)), accese = new Set((z.classi_accese ?? []).map(chiaveClasse));
    const voci = [...conti].map(([k, n]) => ({ k, n, nome: nomeClasse(k), acceso: !spente.has(k) && (accese.has(k) || !SPENTE_ALL_APERTURA.has(k)) }))
      .sort((a, b) => a.nome.localeCompare(b.nome, "it"));
    return voci.map((v) => this.#interruttore(`classe-${v.k}`, `${v.nome} (${numero(v.n)})`, v.acceso, (si) => {
      const s = new Set(spente), a = new Set(accese);
      if (si) {
        s.delete(v.k);
        if (SPENTE_ALL_APERTURA.has(v.k)) a.add(v.k);
      } else {
        s.add(v.k);
        a.delete(v.k);
      }
      cambia({ classi_spente: [...s], classi_accese: [...a] });
    }));
  }
  #propAnnotazione(a: Annotazione, mod: boolean): HTMLElement {
    const cambia = (c: Partial<Annotazione>, unione?: string) => this.cambia(conAnnotazione(this.foglio()!, a.id, c), unione);
    const testa = h("div", { class: "scheda-testa" }, h("span", null, a.tipo === "segnalazione" ? `Segnalazione n. ${a.numero}` : NOMI_ANNOTAZIONI[a.tipo]));
    const apri = a.tipo === "segnalazione" && pulsante({ testo: "Leggi", tipo: "contorno", su: () => this.apriSegnalazione(a.segnalazione) });
    if (!mod) return h("div", { class: "scheda" }, testa, apri);
    const campi: (Node | false)[] = [];
    if (a.tipo === "testo") {
      const t = h("textarea", { rows: "3", maxlength: "5000", "data-k": "testo", "data-di": a.id, oninput: () => cambia({ testo: t.value }, `testo ${a.id}`),
        onblur: () => { this.#storia?.chiudi(); if (!t.value.trim()) { this.cambia(togli(this.foglio()!, new Set([a.id]))); this.#tela.scelti.delete(a.id); } } });
      t.value = a.testo;
      campi.push(campo("Testo", t), h("div", { class: "due" }, this.#numero("alto", "Altezza (mm)", a.alto, (v) => cambia({ alto: v }), { min: 1, max: 100, passo: 0.5 }),
        this.#numero("ruota", "Ruota (gradi)", a.ruota ?? 0, (v) => cambia({ ruota: v }), { passo: 15 })),
      this.#interruttore("grassetto", "Grassetto", !!a.grassetto, (v) => cambia({ grassetto: v })));
    }
    if (a.tipo === "nord") {
      campi.push(h("div", { class: "due" }, this.#numero("angolo", "Angolo (gradi, antiorari)", a.angolo, (v) => cambia({ angolo: v }), { passo: 1 }),
        this.#numero("alto", "Grandezza (mm)", a.alto, (v) => cambia({ alto: v }), { min: 5, max: 200 })));
    }
    if (a.tipo === "nuvola") {
      const r = h("input", { type: "text", maxlength: "10", value: a.revisione ?? "", "data-k": "revisione", onchange: () => cambia({ revisione: r.value.trim() || undefined }) });
      campi.push(campo("Revisione", r));
    }
    if (a.tipo === "legenda") {
      campi.push(campo("Lente", scelta(this.#lenti.map((x) => ({ valore: x.id, testo: x.titolo })), a.lente, (v) => cambia({ lente: v }))),
        this.#numero("larga", "Larga (mm)", a.larga, (v) => cambia({ larga: v }), { min: 20, max: 1000 }));
    }
    if (a.tipo === "scala_grafica") {
      const f = this.foglio()!;
      campi.push(campo("Finestra", scelta(f.finestre.map((z) => ({ valore: z.id, testo: `${titoloFinestra(z)} ${testoScala(z.scala)}` })), a.finestra, (v) => cambia({ finestra: v }))));
    }
    if (a.tipo === "rettangolo" || a.tipo === "nuvola" || a.tipo === "immagine") {
      campi.push(h("div", { class: "due" }, this.#numero("larga", "Larga (mm)", a.larga, (v) => cambia({ larga: v }), { min: 1, max: 5000 }),
        this.#numero("alta", "Alta (mm)", a.alta, (v) => cambia({ alta: v }), { min: 1, max: 5000 })));
    }
    return h("div", { class: "scheda pila" }, testa, apri, campi, this.#azioniScelta(mod, a.id));
  }
  #sezNuova(f: Foglio): (Node | false)[] {
    const versioni = this.#versioni();
    const piani = this.#piani(versioni);
    const b3 = this.#ingombro(versioni);
    const cosa = h("select", { "data-k": "nuova-cosa" },
      piani.length > 0 && h("optgroup", { label: "Piante" }, piani.map((p) => h("option", { value: `p:${p.chiave}` }, `${p.nome} (quota ${numero(p.quota, 2)} m)`))),
      !piani.length && b3 && h("optgroup", { label: "Piante" }, h("option", { value: "p:" }, `Pianta alla base (quota ${numero(b3[2], 2)} m)`)),
      h("optgroup", { label: "Prospetti" }, LATI.map(([v, t]) => h("option", { value: `l:${v}` }, t))),
      h("optgroup", { label: "Assonometrie" }, DIREZIONI.map((d) => h("option", { value: `a:${d.valore}` }, d.testo)),
        this.c.scena.modelli.size > 0 && h("option", { value: "a:vista" }, "Come la vista 3D aperta")),
      h("option", { value: "vuota" }, "Finestra vuota (solo testo e segni)"));
    if (this.#cosa) cosa.value = this.#cosa;
    if (cosa.selectedIndex < 0) cosa.selectedIndex = 0;
    const aggiungi = pulsante({ testo: "Aggiungi", icona: "piu", tipo: "pieno", su: () => {
      this.#cosa = cosa.value;
      const [tipo, ...resto] = cosa.value.split(":");
      const v = resto.join(":");
      let s: Soggetto;
      if (tipo === "p") {
        const p = piani.find((q) => q.chiave === v) ?? { nome: "alla base", quota: b3?.[2] ?? 0 };
        s = { tipo: "pianta", piano: p.nome, quota: p.quota, taglio: 1.2, profondita: 1.25 };
      } else if (tipo === "l") s = { tipo: "prospetto", lato: v as "fronte" };
      else if (tipo === "a") {
        const camera = v === "vista" ? this.c.motore.camera() : null;
        const d = camera ? camera.bersaglio.map((x, i) => x - camera.posizione[i]) as Vec3 : DIREZIONI.find((x) => x.valore === v)!.d;
        s = { tipo: "assonometria", direzione: d, sezioni: camera ? this.c.sezioni.dati() : [] };
      } else s = { tipo: "vuota" };
      const spente = tipo === "a" && v === "vista" ? this.#spenteNel3D() : {};
      void this.#nuovaFinestra(s, spente);
    } });
    aggiungi.dataset.guida = "carta-nuova-finestra";
    aggiungi.dataset.k = "aggiungi";
    const piante = f.finestre.some((z) => z.soggetto.tipo === "pianta");
    return [campo("Che cosa", cosa), h("div", { class: "azioni" }, aggiungi,
      pulsante({ testo: "Sezione", icona: "sezioni", tipo: "contorno", titolo: "Traccia una sezione verticale su una pianta", disabilitato: !piante, premuto: this.#tela.strumento === "sezione",
        su: () => this.#usa("sezione") }),
      pulsante({ testo: "Dettaglio", icona: "esplora", tipo: "contorno", titolo: "Ingrandisci una parte di una finestra", disabilitato: !f.finestre.length, premuto: this.#tela.strumento === "dettaglio",
        su: () => this.#usa("dettaglio") })),
    !piante && h("p", { class: "nota" }, "La sezione si traccia con due tocchi su una pianta: aggiungi prima quella."),
    !versioni.length && h("p", { class: "nota" }, "Nessun modello aperto: sceglili nella scheda Modelli.")];
  }
  #cosa = "";
  /** Le classi spente ora nel 3D, per una finestra «come la vista». */
  #spenteNel3D(): Partial<Finestra> {
    const accese = new Set<string>(), tutte = new Set<string>();
    for (const [id, m] of this.c.scena.modelli) m.voci.forEach((v, i) => {
      tutte.add(v.classe);
      if (!this.c.scena.vociSpente.get(id)?.has(i)) accese.add(v.classe);
    });
    return { classi_spente: [...tutte].filter((k) => !accese.has(k)), classi_accese: [...accese].filter((k) => SPENTE_ALL_APERTURA.has(k)) };
  }
  #sezOggetti(f: Foglio): Node[] {
    const voce = (id: string, testo: string, sotto = "") => h("li", null, h("button", { type: "button", class: "voce", "data-k": `o-${id}`, "aria-pressed": this.#tela.scelti.has(id), onclick: () => this.#scegli(id) },
      h("span", null, testo), sotto && h("span", { class: "nota" }, sotto)));
    if (!f.finestre.length && !f.annotazioni.length) return [h("p", { class: "nota" }, "Il foglio è vuoto.")];
    return [h("ul", { class: "elenco" }, f.finestre.map((z) => voce(z.id, titoloFinestra(z) || "Finestra vuota", testoScala(z.scala))),
      f.annotazioni.map((a) => voce(a.id, a.tipo === "testo" ? `Testo: ${a.testo.slice(0, 40)}` : a.tipo === "segnalazione" ? `Segnalazione n. ${a.numero}` : NOMI_ANNOTAZIONI[a.tipo])))];
  }
  #sezFoglio(f: Foglio): (Node | false)[] {
    const c = f.carta;
    const metti = (x: typeof c) => {
      this.cambia({ ...this.foglio()!, carta: x });
      this.#tela.adatta();
    };
    const iso = !["lungo", "libero"].includes(c.nome);
    const formato = scelta(NOMI_CARTA.map((n) => ({ valore: n, testo: n })), c.nome as (typeof NOMI_CARTA)[number], (n) => metti(carta(n, n === "lungo" || orizzontale(c), c)));
    formato.dataset.k = "formato";
    const margine = (k: keyof typeof c.margini, t: string) => this.#numero(`margine-${k}`, t, c.margini[k], (v) => metti({ ...c, margini: { ...c.margini, [k]: v } }), { min: 0, max: Math.min(200, Math.min(c.larga, c.alta) / 2 - 15), passo: 1 });
    return [
      h("div", { class: "due" }, campo("Formato", formato), iso && campo("Verso", scelta([{ valore: "o", testo: "Orizzontale" }, { valore: "v", testo: "Verticale" }], orizzontale(c) ? "o" : "v", (v) => metti(carta(c.nome, v === "o", c))))),
      !iso && h("div", { class: "due" }, this.#numero("carta-larga", "Larga (mm)", c.larga, (v) => metti(carta(c.nome, true, c, { larga: v, alta: c.alta })), { min: 100, max: 5000 }),
        this.#numero("carta-alta", "Alta (mm)", c.alta, (v) => metti(carta(c.nome, true, c, { larga: c.larga, alta: v })), { min: 100, max: 5000 })),
      h("p", { class: "nota" }, `${numero(c.larga)} × ${numero(c.alta)} mm. Margini in mm:`),
      h("div", { class: "due" }, margine("sinistra", "Sinistra"), margine("destra", "Destra")), h("div", { class: "due" }, margine("alto", "Alto"), margine("basso", "Basso")),
      campo("Passo della griglia (mm)", scelta(["1", "2", "5", "10", "20", "50"].map((v) => ({ valore: v, testo: v })), String(this.#tela.passo), (v) => { this.#tela.passo = Number(v); this.#tela.ridisegna(); this.#disegnaBarra(); })),
    ];
  }
  #sezCartiglio(f: Foglio): (Node | false)[] {
    const attuale = f.cartiglio ? this.#contorno.cartiglio : CARTIGLIO_AURA;
    const voci = [{ valore: "", testo: "Cartiglio di AURA" }, ...this.#cartigli.filter((x) => x.id !== "aura").map((x) => ({ valore: x.id, testo: x.nome }))];
    if (f.cartiglio && !voci.some((v) => v.valore === f.cartiglio)) voci.push({ valore: f.cartiglio, testo: attuale?.nome ?? "Cartiglio che non si legge" });
    const automatici = valoriCartiglio({ ...f, campi: {} }, this.#contorno);
    return [
      campo("Modello", scelta(voci, f.cartiglio ?? "", (v) => {
        const c = this.#cartigli.find((x) => x.id === (v || "aura"));
        const dati = (c?.dati ?? c) as Cartiglio | undefined;
        if (dati?.campi) this.#contorno = { ...this.#contorno, cartiglio: { ...dati, id: v || "aura", nome: c!.nome } };
        this.cambia({ ...this.foglio()!, cartiglio: v || null });
        // se l'elenco non porta il contenuto lo dà la risposta del salvataggio
        void this.#salva?.salva();
      })),
      h("p", { class: "nota" }, "I campi lasciati vuoti si compilano da soli."),
      ...(attuale?.campi ?? []).filter((x, i, l) => l.findIndex((y) => y.chiave === x.chiave) === i).map((x) => {
        const i = h("input", { type: "text", maxlength: "1000", value: f.campi[x.chiave] ?? "", placeholder: automatici[x.chiave] ?? "", "data-k": `campo-${x.chiave}`, onchange: () => {
          const campi = { ...this.foglio()!.campi };
          if (i.value.trim()) campi[x.chiave] = i.value.trim();
          else delete campi[x.chiave];
          this.cambia({ ...this.foglio()!, campi });
        } });
        return campo(x.etichetta || x.chiave.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()), i);
      }),
      !attuale && h("p", { class: "nota" }, "Il cartiglio si vede quando la tavola è salvata."),
    ];
  }
  #sezPenne(f: Foglio): Node[] {
    const modo = f.colori ?? "colori";
    const b = (v: "bn" | "grigi" | "colori", testo: string) => pulsante({ testo, tipo: "contorno", premuto: modo === v, su: () => this.cambia({ ...this.foglio()!, colori: v, penne: penneDi(v, f.penne) }) });
    return [
      h("div", { class: "azioni" }, b("bn", "Bianco e nero"), b("grigi", "Grigi"), b("colori", "Colori")),
      h("table", { class: "penne" }, h("thead", null, h("tr", null, h("th", null, "Linea"), h("th", null, "mm"), h("th", null, "Colore"))),
        h("tbody", null, (Object.keys(NOMI_PENNE) as (keyof Penne)[]).map((k) => {
          const p = f.penne[k];
          const metti = (c: Partial<typeof p>) => this.cambia({ ...this.foglio()!, penne: { ...this.foglio()!.penne, [k]: { ...this.foglio()!.penne[k], ...c } } });
          const s = h("select", { "aria-label": `Spessore: ${NOMI_PENNE[k]}`, "data-k": `penna-${k}`, onchange: () => metti({ spessore: Number(s.value) }) },
            [...new Set([0.05, 0.1, 0.13, 0.18, 0.25, 0.3, 0.35, 0.4, 0.5, 0.7, 1, 1.4, p.spessore])].sort((a, c) => a - c).map((v) => h("option", { value: v }, v.toLocaleString("it-IT"))));
          s.value = String(p.spessore);
          const c = h("input", { type: "color", value: p.colore, "aria-label": `Colore: ${NOMI_PENNE[k]}`, "data-k": `colore-${k}`, onchange: () => metti({ colore: c.value }) });
          return h("tr", null, h("th", { scope: "row" }, NOMI_PENNE[k]), h("td", null, s), h("td", null, c));
        }))),
      pulsante({ testo: "Rimetti le penne normali", tipo: "testo", su: () => this.cambia({ ...this.foglio()!, colori: "colori", penne: structuredClone(PENNE) }) }),
    ];
  }
  #sezStampa(): HTMLElement {
    const pdf = pulsante({ testo: "Stampa in PDF", icona: "scarica", tipo: "pieno", su: () => void this.#stampa(pdf) });
    pdf.dataset.guida = "carta-stampa";
    pdf.dataset.k = "pdf";
    return h("div", { class: "azioni carta-fondo" },
      pulsante({ testo: this.#tela.anteprima ? "Esci dall'anteprima" : "Anteprima di stampa", tipo: "contorno", su: () => this.#anteprima(!this.#tela.anteprima) }),
      this.c.puoScrivere() && pdf);
  }
}

export function penneDi(modo: "bn" | "grigi" | "colori", ora: Penne): Penne {
  const r = structuredClone(ora);
  const grigi: Record<keyof Penne, string> = { sezione: "#000000", proiezione: "#4a4a4a", nascoste: "#8c8c8c", quote: "#3c3c3c", testi: "#000000", segni: "#3c3c3c", squadratura: "#000000" };
  for (const k of Object.keys(r) as (keyof Penne)[]) r[k].colore = modo === "bn" ? "#000000" : modo === "grigi" ? grigi[k] : PENNE[k].colore;
  return r;
}
function leggiSessione(): string | null {
  try {
    return sessionStorage.getItem(APPUNTI);
  } catch {
    return null;
  }
}
function chiediNumero(titolo: string, etichetta: string, valore: number, min: number, max: number, su: (v: number) => void): void {
  const i = h("input", { type: "number", value: valore, min, max, step: "any", autofocus: true });
  const ok = (c: () => void) => {
    const v = Number(i.value);
    if (!(v >= min && v <= max)) return i.focus();
    c();
    su(v);
  };
  const chiudi = dialogo(titolo, [campo(etichetta, i)], (c) => [pulsante({ testo: "Annulla", tipo: "testo", su: c }), pulsante({ testo: "Va bene", tipo: "pieno", su: () => ok(c) })]);
  i.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    ok(chiudi);
  });
  i.select();
}
/** Immagine ridotta a quanto serve per la stampa (al massimo 2000 pixel e 2 MB) e misure in mm a 150 punti per pollice. */
async function immaginePronta(file: File): Promise<{ dati: string; larga: number; alta: number }> {
  const u = URL.createObjectURL(file);
  try {
    const i = new Image();
    i.src = u;
    await i.decode().catch(() => {
      throw new Error("il file non è un'immagine PNG o JPEG.");
    });
    for (let lato = 2000; lato >= 250; lato /= 2) {
      const k = Math.min(1, lato / Math.max(i.naturalWidth, i.naturalHeight));
      const a = h("canvas", { width: Math.max(1, Math.round(i.naturalWidth * k)), height: Math.max(1, Math.round(i.naturalHeight * k)) });
      a.getContext("2d")!.drawImage(i, 0, 0, a.width, a.height);
      const dati = file.type === "image/jpeg" ? a.toDataURL("image/jpeg", 0.88) : a.toDataURL("image/png");
      if (dati.length < 2.6e6) return { dati, larga: (i.naturalWidth / 150) * 25.4, alta: (i.naturalHeight / 150) * 25.4 };
    }
    throw new Error("l'immagine è troppo grande.");
  } finally {
    URL.revokeObjectURL(u);
  }
}
