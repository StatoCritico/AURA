import { ASPETTO, type AspettoPianta, PianteDxf } from "../adattatore/piante_dxf";
import { api, type PiantaDxf } from "../api";
import { duePunti, NOMI_UNITA, type PosizionePianta, type Punto, UNITA } from "../dati/pianta_dxf";
import { avviso, campo, interruttore, pulsante, scelta } from "../ui/comuni";
import { h, messaggioErrore, metri, numero, plurale, sostituisci } from "../ui/dom";
import type { Contesto, Pannello } from "./contesto";

/** Una pianta accesa con le scelte non ancora salvate. */
interface Bozza {
  aspetto: AspettoPianta;
  quota: number;
  piano: string | null;
  unita: string;
  posizione: PosizionePianta | null;
  cambiata: boolean;
}
/** I due punti si toccano prima tutti e due sul disegno, poi sul modello: così non si confonde a che punto si è. */
interface Punti {
  id: string;
  disegno: Punto[];
  modello: Punto[];
  tocca: boolean;
  salvo: boolean;
}
const PASSI = ["il primo punto sul disegno", "il secondo punto sul disegno, lontano dal primo", "il primo punto sul modello", "il secondo punto sul modello"];

/** Piante DXF della sede: accendi e spegni, layer, colore, quota, posizione sul modello. */
export class PannelloPianteDxf implements Pannello {
  readonly id = "piante";
  readonly titolo = "DXF sotto il modello";
  readonly elemento = h("div", { class: "pannello-corpo" });

  /** si crea con la prima pianta accesa: prima non costa niente */
  #piante: PianteDxf | null = null;
  #elenco: PiantaDxf[] | null = null;
  #sede: string | number | null = null;
  #errore = "";
  #apro = new Set<string>();
  #bozze = new Map<string, Bozza>();
  #punti: Punti | null = null;
  #cerco = false;
  #scuro = false;

  constructor(private readonly c: Contesto) {
    c.scena.su("modelli", () => this.#piante?.aggiorna());
  }

  // ---- dall'app ------------------------------------------------------------------------------------
  get aspetta(): boolean {
    return !!this.#punti?.tocca;
  }
  /** Vero dalla prima pianta accesa: da lì in poi la vista salvata dice anche quali sono accese. */
  get usato(): boolean {
    return !!this.#piante;
  }
  accese(): string[] {
    return [...(this.#piante?.aperte.keys() ?? [])];
  }
  /** [inquadra]: no quando si ripristina una vista, che ha già la sua camera. */
  async mostraPiante(ids: string[], inquadra = true): Promise<void> {
    for (const id of this.accese()) if (!ids.includes(id)) this.#spegni(id);
    if (ids.length) {
      await this.#leggi();
      for (const id of ids) await this.#accendi(id);
      if (inquadra && ids.length === 1 && this.#piante?.aperte.has(ids[0])) {
        const pianta = this.#piante.riquadro(ids[0]);
        const modelli = await this.c.motore.riquadro();
        // al suo posto si vede insieme al modello; se è finita lontano si va dov'è
        await this.c.motore.inquadraRiquadro(modelli.isEmpty() || !modelli.intersectsBox(pianta) ? pianta : pianta.clone().union(modelli));
      }
    }
    this.#disegna();
  }
  tema(scuro: boolean): void {
    this.#scuro = scuro;
    this.#piante?.tema(scuro);
  }
  mostra(): void {
    void this.#leggi();
  }
  nascondi(): void {
    this.#chiudiPunti();
  }
  annulla(): void {
    this.#mira(false);
    this.#disegna();
  }
  async tocca(x: number, y: number): Promise<void> {
    const p = this.#punti;
    const d = this.#piante;
    if (this.#cerco || !p || !d) return;
    this.#cerco = true;
    try {
      if (p.disegno.length < 2) {
        const t = d.colpisci(p.id, x, y);
        if (!t) return avviso("Qui non si vede il piano del disegno: gira il modello e riprova.");
        if (!t.agganciato) return avviso("Qui non ci sono linee: tocca uno spigolo o una linea del disegno.");
        p.disegno.push(t.file);
      } else {
        const t = await this.c.motore.aggancia(x, y);
        if (this.#punti !== p || !p.tocca) return; // annullato intanto
        if (!t) return avviso("Qui non c'è il modello: tocca lo stesso punto sul modello.");
        const [mx, my] = this.c.motore.puntoIfc(t);
        p.modello.push([mx, my]);
        if (p.modello.length === 2) this.#calcola(p);
      }
      this.#segna();
      this.#disegna();
    } finally {
      this.#cerco = false;
    }
  }
  #calcola(p: Punti): void {
    const b = this.#bozze.get(p.id)!;
    const r = duePunti(p.disegno, p.modello, UNITA[b.unita]);
    if (!r) {
      p.modello = [];
      return avviso("I due punti sono troppo vicini: rifai i punti sul modello.", "errore");
    }
    this.#mira(false);
    b.posizione = r;
    this.#piante!.cambia(p.id, { posizione: r });
  }

  // ---- elenco --------------------------------------------------------------------------------------
  async #leggi(): Promise<void> {
    if (this.#sede !== this.c.sede) this.#elenco = null;
    this.#sede = this.c.sede;
    try {
      this.#elenco = await api.piante(this.#sede);
      this.#errore = "";
    } catch (e) {
      this.#errore = messaggioErrore(e);
    }
    this.#disegna();
  }
  #bozza(r: PiantaDxf): Bozza {
    return { aspetto: { ...ASPETTO, ...r.aspetto }, quota: r.quota, piano: r.piano, unita: r.unita ?? "m", posizione: r.posizione, cambiata: false };
  }
  async #accendi(id: string): Promise<void> {
    const r = this.#elenco?.find((x) => x.id === id);
    if (!r?.impronta) return void (r && avviso(`${r.titolo}: la pianta non è ancora pronta.`));
    this.#apro.add(id);
    this.#disegna();
    try {
      if (!this.#piante) {
        this.#piante = new PianteDxf(this.c.motore, api.disegnoPianta);
        this.#piante.scuro = this.#scuro;
      }
      const b = this.#bozze.get(id) ?? this.#bozza(r);
      this.#bozze.set(id, b);
      await this.#piante.accendi(id, r.impronta, { aspetto: b.aspetto, posizione: b.posizione, k: UNITA[b.unita], quota: b.quota });
    } catch (e) {
      avviso(`${r.titolo}: ${messaggioErrore(e)}`, "errore");
    } finally {
      this.#apro.delete(id);
      this.#disegna();
    }
  }
  #spegni(id: string): void {
    if (this.#punti?.id === id) this.#chiudiPunti();
    this.#piante?.spegni(id);
    this.#bozze.delete(id);
    this.#disegna();
  }

  #disegna(): void {
    const l = this.#elenco;
    if (this.#errore) {
      return sostituisci(this.elemento, h("div", { class: "errore-riga", role: "alert" }, h("span", null, this.#errore),
        pulsante({ testo: "Riprova", tipo: "testo", su: () => void this.#leggi() })));
    }
    if (!l) return sostituisci(this.elemento, h("p", { class: "vuoto" }, "Leggo le piante della sede…"));
    if (!l.length) return sostituisci(this.elemento, h("p", { class: "vuoto" }, "Nessuna pianta per questa sede. I DXF si caricano in BIM → Modelli → Piante DXF."));
    // chi stava scrivendo o scorrendo i layer non deve perdere il posto
    const aperti = new Set([...this.elemento.querySelectorAll<HTMLElement>("details[open]")].map((d) => d.dataset.chi));
    const alto = this.elemento.scrollTop;
    sostituisci(this.elemento, l.map((r) => this.#riga(r, aperti)));
    this.elemento.scrollTop = alto;
  }
  #riga(r: PiantaDxf, aperti: Set<string | undefined>): HTMLElement {
    const accesa = this.#piante?.aperte.has(r.id) ?? false;
    const b = this.#bozze.get(r.id);
    return h("section", { class: "scheda", "data-pianta": r.id },
      h("div", { class: "scheda-testa" },
        r.impronta ? interruttore(r.titolo, accesa || this.#apro.has(r.id), (v) => (v ? void this.#accendi(r.id) : this.#spegni(r.id)))
          : h("span", { class: "forte" }, r.titolo),
        accesa && pulsante({ icona: "inquadra", titolo: `Inquadra ${r.titolo}`, su: () => void this.c.motore.inquadraRiquadro(this.#piante!.riquadro(r.id)) })),
      h("p", { class: "nota" }, [r.piano, `quota ${metri(b?.quota ?? r.quota)}`, r.nome_file].filter(Boolean).join(" · ")),
      !r.impronta && h("p", { class: "nota" }, r.stato === "errore" ? `Lettura non riuscita: ${r.errore ?? ""}` : "In lettura: si potrà accendere fra poco."),
      accesa && b && this.#dettagli(r, b, aperti));
  }
  #cambia(r: PiantaDxf, b: Bozza, come: Partial<Bozza>, ridisegna = true): void {
    Object.assign(b, come, { cambiata: true });
    this.#piante!.cambia(r.id, { aspetto: b.aspetto, quota: b.quota, k: UNITA[b.unita], posizione: b.posizione });
    if (ridisegna) this.#disegna();
    else this.elemento.querySelector<HTMLButtonElement>(`[data-pianta="${r.id}"] [data-salva]`)?.removeAttribute("disabled");
  }
  #dettagli(r: PiantaDxf, b: Bozza, aperti: Set<string | undefined>): HTMLElement {
    const layer = r.layer ?? [];
    const spenti = new Set(b.aspetto.layer_spenti.map((n) => n.toLowerCase()));
    const veste = (a: Partial<AspettoPianta>, ridisegna = true) => this.#cambia(r, b, { aspetto: { ...b.aspetto, ...a } }, ridisegna);
    const testi = layer.reduce((s, l) => s + l.testi, 0);
    const piani = [...new Map([...this.c.scena.modelli.values()].flatMap((m) => m.piani).filter((p) => p.quota != null)
      .map((p) => [`${p.nome}|${p.quota}`, p] as const)).values()].sort((x, y) => x.quota! - y.quota!);
    const casella = h("input", { type: "number", step: "0.01", value: String(b.quota), "aria-label": "Quota in metri", onchange: () => {
      if (Number.isFinite(casella.valueAsNumber)) this.#cambia(r, b, { quota: casella.valueAsNumber });
    } });
    const opacita = h("output", { class: "conta" }, `${Math.round((1 - b.aspetto.opacita) * 100)}%`);
    const misura = r.misura_m && r.metri_per_unita ? r.misura_m.map((v) => (v / r.metri_per_unita!) * UNITA[b.unita]) : null;
    return h("div", { class: "pila" },
      ...(r.statistiche?.avvisi ?? []).map((a) => h("p", { class: "nota" }, a)),
      h("div", { class: "due" },
        campo("Colore", scelta([{ valore: "disegno", testo: "Quelli del disegno" }, { valore: "uno", testo: "Un colore solo" }], b.aspetto.colore === "disegno" ? "disegno" : "uno",
          (v) => veste({ colore: v === "disegno" ? "disegno" : "#d32f2f" }), "Colore del disegno")),
        b.aspetto.colore === "disegno" ? h("span") : campo("Quale", h("input", { type: "color", value: b.aspetto.colore, "aria-label": "Colore delle linee",
          oninput: (e: Event) => veste({ colore: (e.target as HTMLInputElement).value }, false) }))),
      h("label", { class: "campo" }, h("span", { class: "campo-nome" }, "Trasparenza"), h("div", { class: "cursore" },
        h("input", { type: "range", min: 0, max: 90, step: 10, value: Math.round((1 - b.aspetto.opacita) * 100), "aria-label": "Trasparenza", oninput: (e: Event) => {
          const v = Number((e.target as HTMLInputElement).value);
          opacita.textContent = `${v}%`;
          veste({ opacita: 1 - v / 100 }, false);
        } }), opacita)),
      interruttore("Mostra anche dietro al modello", b.aspetto.davanti, (v) => veste({ davanti: v })),
      testi > 0 && interruttore(`Scritte (${numero(testi)})`, b.aspetto.testi, (v) => veste({ testi: v })),
      h("details", { open: aperti.has(`layer-${r.id}`), "data-chi": `layer-${r.id}` },
        h("summary", null, `Layer: ${layer.length - layer.filter((l) => spenti.has(l.nome.toLowerCase())).length} accesi su ${layer.length}`),
        h("div", { class: "azioni" }, pulsante({ testo: "Tutti", tipo: "testo", su: () => veste({ layer_spenti: [] }) }),
          pulsante({ testo: "Nessuno", tipo: "testo", su: () => veste({ layer_spenti: layer.map((l) => l.nome) }) })),
        layer.map((l) => {
          const i = interruttore(l.nome, !spenti.has(l.nome.toLowerCase()), (v) => veste({
            layer_spenti: v ? b.aspetto.layer_spenti.filter((n) => n.toLowerCase() !== l.nome.toLowerCase()) : [...b.aspetto.layer_spenti, l.nome] }));
          i.title = `${plurale(l.linee, "linea", "linee")}${l.testi ? `, ${plurale(l.testi, "scritta", "scritte")}` : ""}`;
          i.append(h("i", { class: "tinta", style: `background:${l.colore}` }));
          return i;
        })),
      h("h3", null, "Quota e unità"),
      h("div", { class: "due" },
        campo("Piano del modello", scelta([{ valore: "", testo: "Scritta a mano" }, ...piani.map((p, i) => ({ valore: String(i), testo: `${p.nome} (${metri(p.quota!)})` }))],
          String(Math.max(-1, piani.findIndex((p) => p.nome === b.piano && Math.abs(p.quota! - b.quota) < 1e-6))).replace("-1", ""),
          (v) => v && this.#cambia(r, b, { piano: piani[Number(v)].nome, quota: piani[Number(v)].quota! }), "Piano del modello")),
        campo("Quota (m)", casella)),
      campo("Unità di misura del disegno", scelta(Object.keys(UNITA).map((u) => ({ valore: u, testo: NOMI_UNITA[u] })), b.unita, (u) => {
        const p = b.posizione;
        // gli stessi due punti con un'altra unità danno un'altra scala
        this.#cambia(r, b, { unita: u, posizione: p?.disegno && p.modello ? duePunti(p.disegno, p.modello, UNITA[u], p.tieni_scala) : p });
      }, "Unità di misura del disegno"), [r.unita_file ? `Nel file: ${NOMI_UNITA[r.unita_file]}.` : "Il file non la dice.",
        misura && `Il disegno è largo ${metri(misura[0])} e alto ${metri(misura[1])}.`].filter(Boolean).join(" ")),
      this.#posizione(r, b),
      this.c.puoScrivere() && h("div", { class: "azioni" },
        pulsante2("Salva per tutti", !b.cambiata, () => void this.#salva(r, b)),
        b.cambiata && pulsante({ testo: "Annulla le modifiche", tipo: "testo", su: () => this.#cambiaIn(r) })));
  }
  /** Torna a com'è salvata. */
  #cambiaIn(r: PiantaDxf): void {
    const b = this.#bozza(r);
    this.#bozze.set(r.id, b);
    this.#piante!.cambia(r.id, { aspetto: b.aspetto, quota: b.quota, k: UNITA[b.unita], posizione: b.posizione });
    this.#disegna();
  }

  // ---- posizione -------------------------------------------------------------------------------------
  #posizione(r: PiantaDxf, b: Bozza): Node {
    const p = this.#punti?.id === r.id ? this.#punti : null;
    const a = b.posizione;
    const senza = !this.c.scena.modelli.size;
    const scala = a && Math.abs(a.scala_trovata - 1) > 0.002;
    const fatti = p ? p.disegno.length + p.modello.length : 0;
    return h("div", { class: "pila" }, h("h3", null, "Posizione"),
      h("p", { class: "nota" }, a ? `Con due punti: girata di ${numero(a.rotazione, 2)}°, spostata di ${metri(a.traslazione[0])} e ${metri(a.traslazione[1])}.`
        : "Coordinate del file: il disegno sta dove dicono le sue coordinate."),
      scala && h("p", { class: "avviso-riga", role: "status" }, `Fra il disegno e il modello la distanza dei due punti non è uguale: scala ${numero(a.scala_trovata, 4)}. `
        + (r.avviso_scala && !b.cambiata && !p ? `${r.avviso_scala}.` : "Controlla i punti e l'unità di misura.")),
      p && p.tocca && h("p", { class: "avviso-riga", role: "status" }, `Tocca ${PASSI[fatti]}. Esc per smettere.`),
      a && p && fatti === 4 && scala && interruttore("Tieni le misure del disegno (scala 1)", !!a.tieni_scala, (v) => {
        b.posizione = duePunti(p.disegno, p.modello, UNITA[b.unita], v);
        this.#piante!.cambia(r.id, { posizione: b.posizione });
        this.#segna();
        this.#disegna();
      }),
      this.c.puoScrivere() && h("div", { class: "azioni" },
        !p && pulsante({ testo: "Posiziona con due punti", tipo: "contorno", disabilitato: senza, titolo: senza ? "Apri prima un modello" : undefined, su: () => {
          this.#chiudiPunti();
          this.#punti = { id: r.id, disegno: [], modello: [], tocca: false, salvo: false };
          this.#mira(true);
          this.#disegna();
        } }),
        !p && a && pulsante({ testo: "Coordinate del file", tipo: "testo", titolo: "Toglie la posizione salvata", su: () => void this.#salvaPosizione(r, null) }),
        p && fatti === 4 && pulsante({ testo: "Salva la posizione", tipo: "pieno", disabilitato: p.salvo, su: () => void this.#salvaPosizione(r, p) }),
        p && pulsante({ testo: "Ricomincia", tipo: "testo", disabilitato: p.salvo, su: () => {
          [p.disegno, p.modello] = [[], []];
          b.posizione = r.posizione;
          this.#piante!.cambia(r.id, { posizione: b.posizione });
          this.#mira(true);
          this.#segna();
          this.#disegna();
        } }),
        p && pulsante({ testo: "Annulla", tipo: "testo", su: () => { this.#chiudiPunti(); this.#disegna(); } })));
  }
  #mira(si: boolean): void {
    if (si && this.c.misure.attiva) this.c.misure.usa(null);
    if (this.#punti) this.#punti.tocca = si;
    document.body.classList.toggle("mira", si);
  }
  /** Chiude senza salvare: la pianta torna dov'era. */
  #chiudiPunti(): void {
    const p = this.#punti;
    if (!p) return;
    this.#mira(false);
    this.#punti = null;
    this.#piante?.togliSegni();
    const b = this.#bozze.get(p.id);
    const r = this.#elenco?.find((x) => x.id === p.id);
    if (!b || !r) return;
    b.posizione = r.posizione;
    this.#piante?.cambia(p.id, { posizione: b.posizione });
  }
  #segna(): void {
    const p = this.#punti;
    const d = this.#piante!;
    d.togliSegni();
    if (!p) return;
    p.disegno.forEach((q, i) => d.segna(String(i + 1), d.inScena(p.id, q), true));
    const quota = this.#bozze.get(p.id)!.quota;
    p.modello.forEach((q, i) => d.segna(String(i + 1), this.c.motore.puntoScena([q[0], q[1], quota]), false));
  }
  #aggiornata(r: PiantaDxf): void {
    this.#elenco = (this.#elenco ?? []).map((x) => (x.id === r.id ? r : x));
    if (this.#piante?.aperte.has(r.id)) this.#cambiaIn(r);
  }
  async #salva(r: PiantaDxf, b: Bozza): Promise<void> {
    try {
      const nuova = await api.salvaPianta(r.id, { revisione: r.revisione, aspetto: b.aspetto, quota: b.quota, piano: b.piano, unita: b.unita });
      this.#aggiornata(nuova);
      avviso("Salvata: vale per tutti.");
    } catch (e) {
      avviso(messaggioErrore(e), "errore");
    }
  }
  async #salvaPosizione(r: PiantaDxf, p: Punti | null): Promise<void> {
    const b = this.#bozze.get(r.id)!;
    if (b.cambiata) return avviso("Prima salva quota, unità e aspetto, o annulla quelle modifiche.");
    if (p) p.salvo = true;
    this.#disegna();
    try {
      const nuova = await api.posizionePianta(r.id, p ? { revisione: r.revisione, modo: "punti", disegno: p.disegno, modello: p.modello, tieni_scala: !!b.posizione?.tieni_scala }
        : { revisione: r.revisione, modo: "file" });
      this.#punti = null;
      this.#piante?.togliSegni();
      this.#aggiornata(nuova);
      avviso(p ? "Posizione salvata: vale per tutti." : "La pianta torna alle coordinate del file.");
    } catch (e) {
      if (p) p.salvo = false;
      this.#disegna();
      avviso(messaggioErrore(e), "errore");
    }
  }
}

/** Il pulsante «Salva» si riaccende anche senza ridisegnare il pannello (cursori). */
function pulsante2(testo: string, spento: boolean, su: () => void): HTMLButtonElement {
  const b = pulsante({ testo, tipo: "pieno", disabilitato: spento, su });
  b.dataset.salva = "";
  return b;
}
