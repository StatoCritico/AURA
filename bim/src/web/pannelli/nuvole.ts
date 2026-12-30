import { type ColoreNuvola, Nuvole, SCALA_QUOTA } from "../adattatore/nuvole";
import type { Vector3 } from "../adattatore/motore";
import { api, type Rilievo } from "../api";
import { allinea, type Allineamento, type Coppia, type Terna } from "../dati/allinea";
import { avviso, campo, interruttore, pulsante, scelta } from "../ui/comuni";
import { h, messaggioErrore, metri, numero, plurale, sostituisci } from "../ui/dom";
import type { Contesto, Pannello } from "./contesto";

const quanti = (n: number) => (n >= 1e6 ? `${numero(n / 1e6, 1)} ${n < 1_050_000 ? "milione" : "milioni"}` : numero(n));
const milioni = (n: number) => (n >= 1e6 ? `${quanti(n)} di punti` : plurale(n, "punto", "punti"));
const mm = (n: number) => (n < 1000 ? `${numero(n, n < 10 ? 1 : 0)} mm` : metri(n / 1000));
const giorno = (d?: string | null) => (d ? d.slice(0, 10).split("-").reverse().join("/") : "");
const LIMITI = [0, 500_000, 1_000_000, 2_000_000, 4_000_000, 8_000_000, 15_000_000];

/** Che cosa si aspetta dal prossimo tocco sul disegno. */
type Attesa = { per: "misura"; primo: Vector3 | null } | { per: "nuvola" } | { per: "modello"; file: Terna };

/** Rilievi della sede: accendi e spegni, aspetto, misure fra i punti, allineamento con il modello. */
export class PannelloNuvole implements Pannello {
  readonly id = "nuvole";
  readonly titolo = "Rilievi";
  readonly elemento = h("div", { class: "pannello-corpo" });

  /** si crea con il primo rilievo acceso: prima non costa niente */
  #nuvole: Nuvole | null = null;
  #elenco: Rilievo[] | null = null;
  #sede: string | number | null = null;
  #errore = "";
  #apro = new Set<string>();
  #attesa: Attesa | null = null;
  #cerco = false;
  #allinea: { id: string; bozza: Allineamento; coppie: Coppia[]; salvo: boolean } | null = null;
  #lista = h("div", { class: "pila" });
  #aspetto = h("div", { class: "pila" });
  #strumenti = h("div", { class: "pila" });
  #stato = h("p", { class: "nota", role: "status", "data-stato-nuvole": "" });

  constructor(private readonly c: Contesto) {
    this.elemento.append(this.#lista, this.#stato, this.#aspetto, this.#strumenti);
    // arrivato o tolto un modello, la nuvola segue la sua posizione
    c.scena.su("modelli", () => this.#nuvole?.aggiorna());
  }

  // ---- dall'app ------------------------------------------------------------------------------------
  /** Aspetta un tocco sul disegno: il clic non sceglie elementi. */
  get aspetta(): boolean {
    return !!this.#attesa;
  }
  /** Vero dal primo rilievo acceso: da lì in poi la vista salvata dice anche quali sono accesi (o che non ce n'è nessuno). */
  get usato(): boolean {
    return !!this.#nuvole;
  }
  accese(): string[] {
    return [...(this.#nuvole?.aperte.keys() ?? [])];
  }
  /** Accende questi rilievi e spegne gli altri (apertura dall'app, vista salvata). */
  async mostraRilievi(ids: string[]): Promise<void> {
    for (const id of this.accese()) if (!ids.includes(id)) this.#nuvole!.spegni(id);
    if (ids.length) {
      await this.#leggi();
      for (const id of ids) await this.#accendi(id);
    }
    this.#disegna();
  }
  mostra(): void {
    void this.#leggi();
  }
  nascondi(): void {
    this.#aspettaTocco(null);
    this.#chiudiAllinea();
  }
  annulla(): void {
    if (this.#attesa?.per === "modello") this.#aspettaTocco({ per: "nuvola" });
    else this.#aspettaTocco(null);
  }
  async tocca(x: number, y: number): Promise<void> {
    if (this.#cerco) return; // la ricerca sul modello dura un momento: un secondo tocco finirebbe nella coppia sbagliata
    this.#cerco = true;
    try {
      await this.#prendi(x, y);
    } finally {
      this.#cerco = false;
    }
  }
  async #prendi(x: number, y: number): Promise<void> {
    const n = this.#nuvole;
    const t = this.#attesa;
    if (!n || !t) return;
    if (t.per === "misura") {
      const p = n.colpisci(x, y) ?? (await n.colpisciModello(x, y));
      if (!p) return avviso("Qui non c'è un punto: tocca la nuvola o il modello.");
      if (t.primo) n.misura(t.primo, p.scena);
      this.#aspettaTocco({ per: "misura", primo: t.primo ? null : p.scena });
      return;
    }
    const a = this.#allinea;
    if (!a) return;
    if (t.per === "nuvola") {
      const p = n.colpisci(x, y);
      if (p?.nuvola !== a.id || !p.file) return avviso("Tocca un punto della nuvola che si sta allineando.");
      n.segna(String(a.coppie.length + 1), p.scena, true);
      this.#aspettaTocco({ per: "modello", file: p.file });
      return;
    }
    const p = await n.colpisciModello(x, y);
    if (this.#attesa !== t) return; // annullato intanto
    if (!p) return avviso("Qui non c'è il modello: tocca lo stesso punto sul modello.");
    a.coppie.push({ nuvola: t.file, modello: n.ifc(p) });
    this.#calcola();
    this.#aspettaTocco({ per: "nuvola" });
  }

  // ---- elenco --------------------------------------------------------------------------------------
  async #leggi(): Promise<void> {
    if (this.#sede !== this.c.sede) this.#elenco = null;
    this.#sede = this.c.sede;
    try {
      this.#elenco = await api.nuvole(this.#sede);
      this.#errore = "";
    } catch (e) {
      this.#errore = messaggioErrore(e);
    }
    this.#disegna();
  }
  async #accendi(id: string): Promise<void> {
    const r = this.#elenco?.find((x) => x.id === id);
    if (!r?.impronta) return void (r && avviso(`${r.titolo}: il rilievo non è ancora pronto.`));
    this.#apro.add(id);
    this.#disegna();
    try {
      if (!this.#nuvole) {
        this.#nuvole = new Nuvole(this.c.motore, { indice: api.indiceNuvola, blocco: api.bloccoNuvola });
        this.#nuvole.suCambio = () => this.#diStato();
      }
      const primo = !this.#nuvole.aperte.size && !this.c.scena.modelli.size;
      await this.#nuvole.accendi(id, r.impronta, r.allineamento);
      if (primo) await this.c.motore.vista("assonometria", false);
    } catch (e) {
      avviso(`${r.titolo}: ${messaggioErrore(e)}`, "errore");
    } finally {
      this.#apro.delete(id);
      this.#disegna();
    }
  }
  #spegni(id: string): void {
    if (this.#allinea?.id === id) this.#chiudiAllinea();
    this.#nuvole?.spegni(id);
    if (!this.accese().length) this.#aspettaTocco(null);
    this.#disegna();
  }
  async #inquadra(id: string): Promise<void> {
    await this.c.motore.inquadraRiquadro(this.#nuvole!.riquadro(id));
  }

  #disegna(): void {
    const l = this.#elenco;
    if (this.#errore) {
      sostituisci(this.#lista, h("div", { class: "errore-riga", role: "alert" }, h("span", null, this.#errore),
        pulsante({ testo: "Riprova", tipo: "testo", su: () => void this.#leggi() })));
    } else if (!l) sostituisci(this.#lista, h("p", { class: "vuoto" }, "Leggo i rilievi della sede…"));
    else if (!l.length) {
      sostituisci(this.#lista, h("p", { class: "vuoto" }, "Nessun rilievo per questa sede. Le nuvole di punti si caricano in BIM → Modelli → Rilievi."));
    } else sostituisci(this.#lista, l.map((r, i) => this.#riga(r, i)));
    this.#diStato();
    this.#disegnaAspetto();
    this.#disegnaStrumenti();
  }
  #riga(r: Rilievo, i: number): HTMLElement {
    const accesa = this.#nuvole?.aperte.has(r.id) ?? false;
    const apro = this.#apro.has(r.id);
    const a = r.allineamento;
    return h("section", { class: "scheda" },
      h("div", { class: "scheda-testa", "data-guida": i ? undefined : "nuvole-accendi" },
        r.impronta ? interruttore(r.titolo, accesa || apro, (v) => (v ? void this.#accendi(r.id) : this.#spegni(r.id)))
          : h("span", { class: "forte" }, r.titolo),
        accesa && h("i", { class: "tinta", style: `background:${this.#nuvole!.tinta(r.id)}`, title: "Tinta unita di questo rilievo" }),
        accesa && pulsante({ icona: "inquadra", titolo: `Inquadra ${r.titolo}`, su: () => void this.#inquadra(r.id) })),
      h("p", { class: "nota" }, [r.data_rilievo && `rilievo del ${giorno(r.data_rilievo)}`, r.eseguito_da, r.punti && milioni(r.punti),
        r.statistiche?.passo_mm ? `al più un punto ogni ${numero(r.statistiche.passo_mm, 1)} mm` : ""].filter(Boolean).join(" · ")),
      !r.impronta && h("p", { class: "nota" }, r.stato === "errore" ? `Preparazione non riuscita: ${r.errore ?? ""}`
        : `In preparazione${r.avanzamento ? ` (${r.avanzamento}%)` : ""}: si potrà accendere fra poco.`),
      h("p", { class: "nota" }, !a ? "Posizione: coordinate del file" : a.modo === "punti"
        ? `Allineata con ${plurale(a.coppie?.length ?? 0, "coppia", "coppie")} di punti, errore ${mm(a.errore_mm ?? 0)}` : "Posizione scritta a mano"));
  }
  #diStato(): void {
    const n = this.#nuvole;
    if (!n?.aperte.size) return sostituisci(this.#stato);
    const s = n.stato();
    sostituisci(this.#stato, `${milioni(s.disegnati)} a video${s.errore ? ". Alcune parti non arrivano: controlla la connessione"
      : s.attesi ? ", carico il dettaglio…" : ""}`);
    this.#stato.dataset.statoNuvole = s.attesi ? "carico" : "fermo";
  }

  // ---- aspetto -------------------------------------------------------------------------------------
  #disegnaAspetto(): void {
    const n = this.#nuvole;
    if (!n?.aperte.size) return sostituisci(this.#aspetto);
    const ha = n.colori();
    const v = n.aspetto;
    const cursore = (nome: string, min: number, max: number, passo: number, valore: number, scrivi: (x: number) => string, su: (x: number) => void, guida?: string) => {
      const o = h("output", { class: "conta" }, scrivi(valore));
      return h("label", { class: "campo", "data-guida": guida }, h("span", { class: "campo-nome" }, nome), h("div", { class: "cursore" },
        h("input", { type: "range", min, max, step: passo, value: valore, "aria-label": nome, oninput: (e: Event) => {
          const x = Number((e.target as HTMLInputElement).value);
          o.textContent = scrivi(x);
          su(x);
        } }), o));
    };
    const q = v.colore === "quota" ? n.quote() : null;
    const automatico = n.massimo === null;
    const colore = campo("Colore", scelta<ColoreNuvola>([
        { valore: "veri", testo: ha.veri ? "Colori del rilievo" : "Colori del rilievo (non ci sono)" },
        ...(ha.intensita ? [{ valore: "intensita" as const, testo: "Intensità del laser" }] : []),
        { valore: "quota", testo: "Quota" }, { valore: "unita", testo: "Una tinta per rilievo" },
      ], v.colore, (x) => { n.veste({ colore: x }); this.#disegnaAspetto(); }));
    colore.dataset.guida = "nuvole-colore";
    sostituisci(this.#aspetto, h("h3", null, "Aspetto"), colore,
      q && h("div", { class: "scala-quota" }, h("span", null, metri(q[0])),
        h("i", { style: `background:linear-gradient(90deg, ${SCALA_QUOTA.join(", ")})` }), h("span", null, metri(q[1]))),
      cursore("Dimensione dei punti", 1, 8, 0.5, v.misura, (x) => `${numero(x, 1)} px`, (x) => n.veste({ misura: x }), "nuvole-dimensione"),
      cursore("Trasparenza", 0, 90, 10, Math.round((1 - v.opacita) * 100), (x) => `${x}%`, (x) => n.veste({ opacita: 1 - x / 100 })),
      campo("Punti a video", scelta(LIMITI.map((x) => ({
        valore: String(x), testo: x ? `Al massimo ${quanti(x)}` : `Automatico (ora ${quanti(Math.round(n.limite / 1e5) * 1e5)})`,
      })), String(automatico ? 0 : n.massimo), (x) => { n.massimo = Number(x) || null; n.aggiorna(); }),
        "Se il disegno va a scatti scegli un numero più basso: cambia il dettaglio, non la nuvola."),
      interruttore("Mostra anche i punti dietro al modello", v.davanti, (x) => n.veste({ davanti: x })));
  }

  // ---- misure e allineamento -------------------------------------------------------------------------
  #aspettaTocco(a: Attesa | null): void {
    if (a && this.c.misure.attiva) this.c.misure.usa(null);
    this.#attesa = a;
    document.body.classList.toggle("mira", !!a);
    if (this.#nuvole?.aperte.size) this.#segna();
    this.#disegnaStrumenti();
  }
  #disegnaStrumenti(): void {
    const n = this.#nuvole;
    if (!n?.aperte.size) return sostituisci(this.#strumenti);
    if (this.#allinea) return sostituisci(this.#strumenti, this.#moduloAllinea());
    const t = this.#attesa;
    const accese = (this.#elenco ?? []).filter((r) => n.aperte.has(r.id));
    sostituisci(this.#strumenti, h("h3", null, "Misura e posizione"),
      h("div", { class: "azioni" },
        pulsante({ icona: "misure", testo: "Misura fra due punti", tipo: "contorno", guida: "nuvole-misura", premuto: t?.per === "misura",
          su: () => this.#aspettaTocco(t?.per === "misura" ? null : { per: "misura", primo: null }) }),
        this.c.puoScrivere() && accese.map((r, i) => {
          const b = pulsante({ testo: accese.length > 1 ? `Allinea ${r.titolo}` : "Allinea al modello", tipo: "contorno", su: () => this.#apriAllinea(r) });
          if (!i) b.dataset.guida = "nuvole-allinea";
          return b;
        })),
      t?.per === "misura" && h("p", { class: "nota" }, t.primo ? "Tocca il secondo punto. Esc per finire." : "Tocca il primo punto, sulla nuvola o sul modello."),
      n.misure.length > 0 && h("ul", { class: "elenco" }, n.misure.map((m) => h("li", null,
        h("strong", null, `${numero(m.distanza, 3)} m`),
        h("span", { class: "nota" }, `in pianta ${numero(m.inPianta, 3)} · dislivello ${numero(m.dislivello, 3)}`),
        pulsante({ icona: "cestino", titolo: "Togli la misura", su: () => { m.togli(); this.#disegnaStrumenti(); } })))),
      n.misure.length > 0 && h("p", { class: "nota" }, "La precisione è quella del rilievo e dello sfoltimento: per distanze piccole conviene ripetere la misura."));
  }
  #apriAllinea(r: Rilievo): void {
    const a = r.allineamento;
    this.#allinea = {
      id: r.id, salvo: false, coppie: a?.modo === "punti" ? [...(a.coppie ?? [])] : [],
      bozza: a ?? { modo: "mano", rotazione: 0, perno: this.#nuvole!.perno(r.id), traslazione: [0, 0, 0] },
    };
    this.#aspettaTocco(null);
  }
  /** Chiude senza salvare: la nuvola torna dov'era. */
  #chiudiAllinea(): void {
    const a = this.#allinea;
    if (!a) return;
    this.#allinea = null;
    this.#nuvole?.togliSegni();
    this.#nuvole?.allinea(a.id, this.#elenco?.find((r) => r.id === a.id)?.allineamento ?? null);
    this.#aspettaTocco(null);
  }
  #calcola(): void {
    const a = this.#allinea!;
    if (a.coppie.length < 2) return;
    const r = allinea(a.coppie);
    if (!r) return avviso("I punti sono troppo vicini in pianta: servono punti lontani fra loro per trovare la rotazione.", "errore");
    a.bozza = r;
    this.#nuvole!.allinea(a.id, r);
  }
  /** Segni numerati delle coppie già prese; quello in sospeso resta finché non si tocca il modello. */
  #segna(): void {
    const n = this.#nuvole!;
    n.togliSegni();
    const a = this.#allinea;
    if (!a || !n.aperte.has(a.id)) return;
    a.coppie.forEach((c, i) => {
      n.segna(String(i + 1), n.inScena(a.id, c.nuvola), true);
      n.segna(String(i + 1), this.c.motore.puntoScena(c.modello), false);
    });
    if (this.#attesa?.per === "modello") n.segna(String(a.coppie.length + 1), n.inScena(a.id, this.#attesa.file), true);
  }
  #moduloAllinea(): HTMLElement {
    const a = this.#allinea!;
    const n = this.#nuvole!;
    const t = this.#attesa;
    const b = a.bozza;
    const casella = (nome: string, valore: number, su: (x: number) => void, passo = 0.001) => campo(nome, h("input", {
      type: "number", step: passo, value: Number(valore.toFixed(4)), "aria-label": nome, onchange: (e: Event) => {
        const x = Number((e.target as HTMLInputElement).value);
        if (!Number.isFinite(x)) return;
        // toccando i numeri le coppie non valgono più: è una posizione scritta a mano
        a.bozza = { modo: "mano", rotazione: a.bozza.rotazione, perno: a.bozza.perno, traslazione: [...a.bozza.traslazione] };
        a.coppie = [];
        su(x);
        n.allinea(a.id, a.bozza);
        this.#segna();
        this.#disegnaStrumenti();
      },
    }));
    const scarti = b.scarti_mm ?? [];
    const senza = !this.c.scena.modelli.size;
    return h("div", { class: "pila allinea" }, h("h3", null, "Allinea al modello"),
      h("p", { class: "nota" }, "Se il rilievo è già nelle coordinate del modello non serve. Altrimenti tocca lo stesso punto (uno spigolo, un angolo) prima "
        + "sulla nuvola e poi sul modello, per almeno due punti lontani fra loro; con tre si vede anche l'errore."),
      h("div", { class: "azioni" }, pulsante({ testo: t ? "Smetti di toccare" : a.coppie.length ? "Aggiungi una coppia" : "Tocca i punti", tipo: t ? "tonale" : "pieno", premuto: !!t,
        disabilitato: senza, titolo: senza ? "Apri prima un modello" : undefined, su: () => this.#aspettaTocco(t ? null : { per: "nuvola" }) })),
      t && h("p", { class: "avviso-riga", role: "status" }, t.per === "nuvola" ? `Punto ${a.coppie.length + 1}: toccalo sulla nuvola.`
        : `Punto ${a.coppie.length + 1}: ora tocca lo stesso punto sul modello.`),
      a.coppie.length > 0 && h("ul", { class: "elenco" }, a.coppie.map((_, i) => h("li", null, h("span", null, `Punto ${i + 1}`),
        h("strong", null, scarti[i] === undefined ? "in attesa del secondo" : `scarto ${mm(scarti[i])}`),
        pulsante({ icona: "cestino", titolo: `Togli il punto ${i + 1}`, su: () => {
          a.coppie.splice(i, 1);
          if (a.coppie.length > 1) this.#calcola();
          else a.bozza = { ...a.bozza, modo: "mano", scarti_mm: undefined, errore_mm: undefined };
          this.#aspettaTocco(this.#attesa);
        } })))),
      b.modo === "punti" && h("p", { class: "totale" }, h("strong", null, `Errore ${mm(b.errore_mm ?? 0)}`),
        h("span", { class: "nota" }, a.coppie.length < 3 ? "con due soli punti dice solo se la loro distanza è uguale: aggiungine un terzo"
          : (b.errore_mm ?? 0) > 50 ? "alto: controlla i punti con lo scarto maggiore, o l'unità di misura del file" : "media quadratica degli scarti")),
      h("details", { open: b.modo === "mano" && !a.coppie.length && (b.rotazione !== 0 || b.traslazione.some((x) => x !== 0)) }, h("summary", null, "Scrivi i numeri a mano"),
        h("div", { class: "due" },
          casella("Sposta in X (m)", b.traslazione[0], (x) => { a.bozza.traslazione[0] = x; }),
          casella("Sposta in Y (m)", b.traslazione[1], (x) => { a.bozza.traslazione[1] = x; }),
          casella("Sposta in Z (m)", b.traslazione[2], (x) => { a.bozza.traslazione[2] = x; }),
          casella("Ruota (gradi)", b.rotazione, (x) => { a.bozza.rotazione = x; }, 0.01)),
        h("p", { class: "nota" }, `La rotazione è antioraria vista dall'alto, attorno al punto X ${numero(b.perno[0], 2)}, Y ${numero(b.perno[1], 2)} del file.`)),
      h("div", { class: "azioni" },
        pulsante({ testo: "Salva", tipo: "pieno", disabilitato: a.salvo || a.coppie.length === 1, su: () => void this.#salva(false) }),
        pulsante({ testo: "Coordinate del file", tipo: "testo", titolo: "Toglie l'allineamento", disabilitato: a.salvo, su: () => void this.#salva(true) }),
        pulsante({ testo: "Annulla", tipo: "testo", su: () => this.#chiudiAllinea() })));
  }
  async #salva(togli: boolean): Promise<void> {
    const a = this.#allinea!;
    const { modo, rotazione, perno, traslazione } = a.bozza;
    a.salvo = true;
    this.#disegnaStrumenti();
    try {
      const r = await api.allineaNuvola(a.id, togli ? { modo: "file" } : modo === "punti" ? { modo, coppie: a.coppie } : { modo, rotazione, perno, traslazione });
      this.#elenco = (this.#elenco ?? []).map((x) => (x.id === r.id ? r : x));
      avviso(togli ? "Il rilievo torna alle coordinate del file." : "Posizione salvata: vale per tutti.");
      this.#chiudiAllinea();
      this.#disegna();
    } catch (e) {
      a.salvo = false;
      this.#disegnaStrumenti();
      avviso(messaggioErrore(e), "errore");
    }
  }
}
