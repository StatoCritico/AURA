import type { Prospetto, Quota, Richiesta, Tracciato } from "../adattatore/piante";
import {
  disegna, FORMATI, geometriaQuota, PittoreCanvas, PittorePdf, SCALE, scalaAdatta, type Tavola, trasformazione,
} from "../dati/tavola";
import type { Modello } from "../dati/modello";
import { h, messaggioErrore, nomeFile, numero, scaricaFile, sostituisci } from "../ui/dom";
import { avviso, campo, interruttore, pulsante, scelta } from "../ui/comuni";
import type { Soggetto, Vec2 } from "../dati/foglio";
import type { Contesto, Pannello } from "./contesto";

const PROSPETTI: { valore: Prospetto; testo: string }[] = [
  { valore: "fronte", testo: "Prospetto fronte" }, { valore: "retro", testo: "Prospetto retro" },
  { valore: "sinistra", testo: "Prospetto sinistro" }, { valore: "destra", testo: "Prospetto destro" },
];

/** Piante e prospetti: nel 3D (taglio e vista dall'alto) e come tavola in scala con quote, DXF, PDF e PNG. */
export class PannelloTavole implements Pannello {
  readonly id = "tavole";
  readonly titolo = "Piante e DXF";
  readonly elemento: HTMLElement;
  /** il foglio, sopra il 3D mentre la tavola è aperta */
  readonly foglio: HTMLElement;
  #tela = h("canvas", { tabindex: "0", role: "img", "aria-label": "Tavola" });
  #controlli = h("div", { class: "pila" });
  #stato = h("p", { class: "nota", role: "status" });
  #soggetto = "";
  #altezza = 1.2;
  #tracciato: Tracciato | null = null;
  #quote: Quota[] = [];
  #formato = FORMATI[1];
  #scala = 100;
  #nascoste = false;
  #titoli = { titolo: "", sottotitolo: "", nota: "" };
  #lavora = false;
  #vista = { k: 1, x: 0, y: 0 };
  #quota: { passo: 0 | 1 | 2; a?: [number, number]; b?: [number, number]; mouse?: [number, number] } | null = null;
  #punti: Float32Array = new Float32Array();
  #dita = new Map<number, { x: number; y: number }>();

  constructor(
    private readonly c: Contesto,
    private readonly inCarta: (s: Soggetto, o: { formato: string; scala: number; titolo: string; nascoste: boolean; spente: string[];
      quote: { a: Vec2; b: Vec2; distanza: number }[] }) => void,
  ) {
    this.elemento = h("div", { class: "pannello-corpo" }, this.#controlli, this.#stato);
    this.foglio = h("div", { class: "foglio", hidden: true }, this.#tela);
    this.#eventi();
    new ResizeObserver(() => { if (this.#tracciato) this.#ridisegna(); }).observe(this.foglio);
    c.scena.su("modelli", () => {
      this.#soggetto = "";
      this.#chiudiFoglio();
      if (this.elemento.isConnected) this.#disegnaControlli();
    });
    this.#disegnaControlli();
  }
  mostra(): void {
    this.#disegnaControlli();
    this.foglio.hidden = !this.#tracciato;
  }
  nascondi(): void {
    this.foglio.hidden = true;
    this.#quota = null;
  }
  /** I piani di tutti i modelli; quelli con nome e quota uguali contano una volta. */
  #piani(): { chiave: string; nome: string; quota: number }[] {
    const r = new Map<string, { chiave: string; nome: string; quota: number }>();
    for (const m of this.c.scena.modelli.values()) {
      for (const p of m.piani) {
        if (p.quota == null) continue;
        const k = `${p.nome}|${p.quota.toFixed(2)}`;
        if (!r.has(k)) r.set(k, { chiave: `piano:${k}`, nome: p.nome, quota: p.quota });
      }
    }
    return [...r.values()].sort((a, b) => a.quota - b.quota);
  }
  #disegnaControlli(): void {
    const piani = this.#piani();
    if (!this.#soggetto) this.#soggetto = piani[0]?.chiave ?? "fronte";
    const soggetto = h("select", { onchange: () => { this.#soggetto = soggetto.value; this.#disegnaControlli(); } },
      piani.length > 0 && h("optgroup", { label: "Piante" }, piani.map((p) => h("option", { value: p.chiave }, `${p.nome} (quota ${numero(p.quota, 2)} m)`))),
      h("optgroup", { label: "Prospetti" }, PROSPETTI.map((p) => h("option", { value: p.valore }, p.testo))));
    soggetto.value = this.#soggetto;
    const pianta = this.#soggetto.startsWith("piano:");
    const altezza = h("input", { type: "number", min: "0.1", max: "10", step: "0.1", value: this.#altezza,
      onchange: () => (this.#altezza = Math.min(10, Math.max(0.1, Number(altezza.value) || 1.2))) });
    const testo = (k: keyof typeof this.titoli, etichetta: string) => {
      const i = h("input", { type: "text", maxlength: "120", value: this.titoli[k], oninput: () => { this.titoli[k] = i.value; this.#ridisegna(); } });
      return campo(etichetta, i);
    };
    const t = this.#tracciato;
    sostituisci(this.#controlli,
      !this.c.scena.modelli.size && h("p", { class: "vuoto" }, "Apri prima un modello."),
      campo("Disegno", soggetto),
      pianta && campo("Altezza del taglio sul piano (m)", altezza),
      h("div", { class: "azioni" },
        pianta && pulsante({ testo: "Vedi nel 3D", tipo: "contorno", su: () => {
          const p = piani.find((x) => x.chiave === this.#soggetto);
          if (p) { this.#chiudiFoglio(); void this.pianta3d(p.quota); }
        } }),
        pulsante({ testo: t ? "Rigenera" : "Genera la tavola", tipo: t ? "contorno" : "pieno", disabilitato: this.#lavora || !this.c.scena.modelli.size,
          su: () => void this.#genera() })),
      h("p", { class: "nota" }, "Si disegnano solo gli elementi visibili: spegni prima le classi che non servono."),
      t && [
        h("h3", null, "Foglio"),
        h("div", { class: "due" },
          campo("Formato", scelta(FORMATI.map((f) => ({ valore: f.nome, testo: f.nome })), this.#formato.nome, (v) => {
            this.#formato = FORMATI.find((f) => f.nome === v)!;
            this.#adatta();
            this.#ridisegna();
          })),
          campo("Scala", scelta([...new Set([...SCALE, this.#scala])].sort((a, b) => a - b).map((s) => ({ valore: String(s), testo: `1:${s}` })),
            String(this.#scala), (v) => { this.#scala = Number(v); this.#ridisegna(); }))),
        testo("titolo", "Titolo"), testo("sottotitolo", "Sottotitolo"), testo("nota", "Nota"),
        interruttore("Linee nascoste", this.#nascoste, (v) => { this.#nascoste = v; this.c.piante.nascoste(v); this.#ridisegna(); }),
        h("div", { class: "azioni" },
          pulsante({ testo: "Quota", icona: "misure", tipo: "contorno", premuto: !!this.#quota,
            titolo: "Tocca due punti, poi dove mettere la quota", su: () => { this.#quota = this.#quota ? null : { passo: 0 }; this.#disegnaControlli(); } }),
          this.#quote.length > 0 && pulsante({ testo: "Togli l'ultima", tipo: "testo", su: () => {
            const q = this.#quote.pop();
            if (q) this.c.piante.togliQuota(q.uuid);
            this.#disegnaControlli();
            this.#ridisegna();
          } })),
        this.#quota && h("p", { class: "nota" }, "Tocca il primo punto, il secondo, poi la posizione della quota. Il segno si aggancia agli estremi delle linee."),
        h("h3", null, "Scarica"),
        h("div", { class: "azioni" },
          pulsante({ testo: "DXF", icona: "scarica", tipo: "tonale", titolo: "Disegno in metri per il CAD", su: () => this.#dxf() }),
          pulsante({ testo: "PDF", icona: "scarica", tipo: "tonale", titolo: "Tavola in scala", su: () => void this.#pdf() }),
          pulsante({ testo: "PNG", icona: "scarica", tipo: "tonale", titolo: "Immagine della tavola", su: () => this.#png() })),
        this.c.puoScrivere() && pulsante({ testo: "Porta nello spazio carta", icona: "tavole", tipo: "contorno",
          titolo: "Questo disegno diventa una finestra di un foglio: con altre finestre, il cartiglio e le revisioni", su: () => this.#portaInCarta() }),
        pulsante({ testo: "Torna al modello", tipo: "testo", su: () => { this.#chiudiFoglio(); this.#disegnaControlli(); } }),
      ]);
  }
  get titoli() {
    return this.#titoli;
  }
  #chiudiFoglio(): void {
    this.#tracciato = null;
    this.#quote = [];
    this.#quota = null;
    this.foglio.hidden = true;
    this.c.piante.chiudi();
    this.#stato.textContent = "";
  }
  #adatta(): void {
    if (this.#tracciato) this.#scala = scalaAdatta(this.#tracciato, this.#formato);
    this.#vista = { k: 0, x: 0, y: 0 };
    this.#disegnaControlli();
  }
  /** Taglio orizzontale e vista ortografica dall'alto nel modello. */
  async pianta3d(quota: number): Promise<void> {
    const { motore, sezioni } = this.c;
    const y = (z: number) => motore.puntoScena([0, 0, z]);
    sezioni.togliTutte();
    const giu = motore.direzioneScena([0, 0, -1]);
    sezioni.crea("Pianta: taglio", giu, y(quota + this.#altezza), false);
    sezioni.crea("Pianta: fondo", giu.clone().negate(), y(quota - 0.5), false);
    await motore.proiezione(true);
    await motore.vista("alto");
    await motore.naviga("pianta");
    this.c.aggiornaStato();
  }
  async apriPiano(m: Modello, i: number): Promise<void> {
    const p = m.piani[i];
    if (p?.quota == null) return avviso("Questo piano non ha una quota: la pianta non si può fare.", "errore");
    this.#soggetto = `piano:${p.nome}|${p.quota.toFixed(2)}`;
    this.#disegnaControlli();
    await this.pianta3d(p.quota);
  }

  async #genera(): Promise<void> {
    const { motore, piante } = this.c;
    const piano = this.#piani().find((p) => p.chiave === this.#soggetto);
    let r: Richiesta;
    if (piano) {
      const y = (z: number) => motore.puntoScena([0, 0, z]).y;
      r = { tipo: "pianta", taglio: y(piano.quota + this.#altezza), sotto: y(piano.quota - 0.05) };
    } else r = { tipo: "prospetto", lato: (PROSPETTI.find((p) => p.valore === this.#soggetto) ?? PROSPETTI[0]).valore };
    this.#lavora = true;
    this.#tracciato = null;
    this.#quote = [];
    this.#quota = null;
    this.#disegnaControlli();
    this.#stato.textContent = "Preparo il disegno…";
    try {
      const t = await piante.genera(r, (s, q) => {
        this.#stato.textContent = q === undefined ? s : `${s} ${Math.round(q * 100)}%`;
      });
      if (!t.sezione.length && !t.proiezione.length) throw new Error("A questa altezza non c'è nulla da disegnare.");
      this.#tracciato = t;
      const punti = new Float32Array(t.sezione.length + t.proiezione.length);
      punti.set(t.sezione);
      punti.set(t.proiezione, t.sezione.length);
      this.#punti = punti;
      const nomi = [...this.c.scena.modelli.values()].map((m) => m.titolo).join(", ");
      this.#titoli = {
        titolo: piano ? `Pianta – ${piano.nome}` : PROSPETTI.find((p) => p.valore === this.#soggetto)!.testo,
        sottotitolo: nomi,
        nota: piano ? `Taglio a ${numero(this.#altezza, 2)} m dal piano (quota ${numero(piano.quota, 2)} m). Disegno ricavato dal modello IFC.`
          : "Disegno ricavato dal modello IFC.",
      };
      this.#stato.textContent = `${numero((t.sezione.length + t.proiezione.length) / 4)} linee.`;
      this.foglio.hidden = !this.elemento.isConnected;
      this.#adatta();
    } catch (e) {
      this.#stato.textContent = "";
      avviso(`Tavola non generata: ${messaggioErrore(e)}`, "errore");
    } finally {
      this.#lavora = false;
      this.#disegnaControlli();
      this.#ridisegna();
    }
  }

  /** Le classi spente nel 3D restano spente; elementi nascosti o isolati a mano no: la finestra si rifà dal modello. */
  #portaInCarta(): void {
    const piano = this.#piani().find((p) => p.chiave === this.#soggetto);
    const s: Soggetto = piano
      ? { tipo: "pianta", piano: piano.nome, quota: piano.quota, taglio: this.#altezza, profondita: this.#altezza + 0.05 }
      : { tipo: "prospetto", lato: (PROSPETTI.find((p) => p.valore === this.#soggetto) ?? PROSPETTI[0]).valore };
    const accese = new Set<string>(), tutte = new Set<string>();
    for (const [id, m] of this.c.scena.modelli) {
      m.voci.forEach((v, i) => {
        tutte.add(v.classe);
        if (!this.c.scena.vociSpente.get(id)?.has(i)) accese.add(v.classe);
      });
    }
    // le quote della pianta sono già nelle coordinate del disegno; quelle dei prospetti si misurano da un altro punto
    if (!piano && this.#quote.length) avviso("Le quote del prospetto non si portano nel foglio: vanno rimesse lì.");
    this.inCarta(s, { formato: this.#formato.nome, scala: this.#scala, titolo: this.#titoli.titolo, nascoste: this.#nascoste,
      spente: [...tutte].filter((c) => !accese.has(c)), quote: piano ? this.#quote : [] });
  }

  // ---- foglio -----------------------------------------------------------------------------------
  #tavola(): Tavola {
    return {
      formato: this.#formato, scala: this.#scala, tracciato: this.#tracciato!, quote: this.#quote, nascoste: this.#nascoste,
      ...this.#titoli, data: new Date().toLocaleDateString("it-IT"),
    };
  }
  #ridisegna(): void {
    if (!this.#tracciato || this.foglio.hidden) return;
    const r = Math.min(2, devicePixelRatio || 1);
    const l = this.foglio.clientWidth;
    const a = this.foglio.clientHeight;
    if (!l || !a) return;
    this.#tela.width = l * r;
    this.#tela.height = a * r;
    const f = this.#formato;
    if (!this.#vista.k) {
      const k = Math.min((l - 24) / f.larga, (a - 24) / f.alta);
      this.#vista = { k, x: (l - f.larga * k) / 2, y: (a - f.alta * k) / 2 };
    }
    const { k, x, y } = this.#vista;
    const g = this.#tela.getContext("2d")!;
    g.setTransform(r * k, 0, 0, r * k, r * x, r * y);
    g.fillStyle = "#fff";
    g.shadowColor = "rgba(0,0,0,.35)";
    g.shadowBlur = 10 * r;
    g.fillRect(0, 0, f.larga, f.alta);
    g.shadowColor = "transparent";
    g.shadowBlur = 0;
    const t = this.#tavola();
    disegna(t, new PittoreCanvas(g, k));
    this.#disegnaQuota(g, t);
  }
  #disegnaQuota(g: CanvasRenderingContext2D, t: Tavola): void {
    const q = this.#quota;
    if (!q?.mouse) return;
    const { k, dx, dy } = trasformazione(t);
    const mm = ([x, y]: [number, number]): [number, number] => [x * k + dx, y * k + dy];
    g.setLineDash([]);
    g.strokeStyle = g.fillStyle = "#d03238";
    g.lineWidth = 1.5 / this.#vista.k;
    if (q.passo === 2) {
      const l = geometriaQuota(this.#provvisoria()!).linee;
      g.beginPath();
      for (let i = 0; i < l.length; i += 4) {
        g.moveTo(...mm([l[i], l[i + 1]]));
        g.lineTo(...mm([l[i + 2], l[i + 3]]));
      }
      g.stroke();
      return;
    }
    if (q.a) {
      g.beginPath();
      g.moveTo(...mm(q.a));
      g.lineTo(...mm(q.mouse));
      g.stroke();
    }
    const [x, y] = mm(q.mouse);
    const m = 4 / this.#vista.k;
    g.strokeRect(x - m, y - m, 2 * m, 2 * m);
  }
  #provvisoria(): Quota | null {
    const q = this.#quota;
    if (!q?.a || !q.b || !q.mouse) return null;
    const l = Math.hypot(q.b[0] - q.a[0], q.b[1] - q.a[1]) || 1;
    const d = ((q.mouse[0] - q.a[0]) * -(q.b[1] - q.a[1]) + (q.mouse[1] - q.a[1]) * (q.b[0] - q.a[0])) / l;
    return { uuid: "", a: q.a, b: q.b, distanza: d };
  }
  /** Dal puntatore ai metri del disegno, agganciandosi all'estremo di linea più vicino (12 pixel). */
  #metri(e: PointerEvent, aggancia: boolean): [number, number] {
    const r = this.#tela.getBoundingClientRect();
    const { k, dx, dy } = trasformazione(this.#tavola());
    const p: [number, number] = [
      ((e.clientX - r.left - this.#vista.x) / this.#vista.k - dx) / k, ((e.clientY - r.top - this.#vista.y) / this.#vista.k - dy) / k,
    ];
    if (!aggancia) return p;
    let meglio = 12 / this.#vista.k / k;
    let preso = p;
    const s = this.#punti;
    for (let i = 0; i < s.length; i += 2) {
      const ax = Math.abs(s[i] - p[0]);
      if (ax > meglio) continue;
      const d = Math.hypot(ax, s[i + 1] - p[1]);
      if (d < meglio) {
        meglio = d;
        preso = [s[i], s[i + 1]];
      }
    }
    return preso;
  }
  #eventi(): void {
    const t = this.#tela;
    let mosso = 0;
    let distanza = 0;
    let prossimo = 0;
    const presto = () => {
      cancelAnimationFrame(prossimo);
      prossimo = requestAnimationFrame(() => this.#ridisegna());
    };
    const zoom = (cx: number, cy: number, f: number) => {
      const v = this.#vista;
      const k = Math.min(60, Math.max(0.2, v.k * f));
      v.x = cx - ((cx - v.x) * k) / v.k;
      v.y = cy - ((cy - v.y) * k) / v.k;
      v.k = k;
      presto();
    };
    t.addEventListener("wheel", (e) => {
      e.preventDefault();
      const r = t.getBoundingClientRect();
      zoom(e.clientX - r.left, e.clientY - r.top, Math.exp(-e.deltaY * 0.0015));
    }, { passive: false });
    t.addEventListener("pointerdown", (e) => {
      t.setPointerCapture(e.pointerId);
      this.#dita.set(e.pointerId, { x: e.clientX, y: e.clientY });
      mosso = 0;
      distanza = 0;
    });
    t.addEventListener("pointermove", (e) => {
      const d = this.#dita.get(e.pointerId);
      if (d) {
        const ax = e.clientX - d.x, ay = e.clientY - d.y;
        mosso += Math.abs(ax) + Math.abs(ay);
        d.x = e.clientX;
        d.y = e.clientY;
        if (this.#dita.size === 2) {
          const [a, b] = [...this.#dita.values()];
          const n = Math.hypot(a.x - b.x, a.y - b.y);
          const r = t.getBoundingClientRect();
          if (distanza) zoom((a.x + b.x) / 2 - r.left, (a.y + b.y) / 2 - r.top, n / distanza);
          distanza = n;
        } else if (mosso > 4) {
          this.#vista.x += ax;
          this.#vista.y += ay;
          presto();
        }
      }
      if (this.#quota && this.#tracciato) {
        this.#quota.mouse = this.#metri(e, this.#quota.passo < 2);
        presto();
      }
    });
    const su = (e: PointerEvent) => {
      if (!this.#dita.delete(e.pointerId) || mosso > 6 || e.type === "pointercancel" || !this.#quota || !this.#tracciato) return;
      const q = this.#quota;
      q.mouse = this.#metri(e, q.passo < 2);
      if (q.passo === 0) {
        q.a = q.mouse;
        q.passo = 1;
      } else if (q.passo === 1) {
        if (Math.hypot(q.mouse[0] - q.a![0], q.mouse[1] - q.a![1]) < 0.01) return;
        q.b = q.mouse;
        q.passo = 2;
      } else {
        const p = this.#provvisoria()!;
        const fatta = this.c.piante.aggiungiQuota(p.a, p.b, p.distanza);
        if (fatta) this.#quote.push(fatta);
        this.#quota = { passo: 0 };
        this.#disegnaControlli();
      }
      this.#ridisegna();
    };
    t.addEventListener("pointerup", su);
    t.addEventListener("pointercancel", su);
    t.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && this.#quota) {
        e.stopPropagation();
        this.#quota = null;
        this.#disegnaControlli();
        this.#ridisegna();
      }
      const passo: Record<string, [number, number]> = { ArrowLeft: [40, 0], ArrowRight: [-40, 0], ArrowUp: [0, 40], ArrowDown: [0, -40] };
      if (passo[e.key]) {
        e.preventDefault();
        this.#vista.x += passo[e.key][0];
        this.#vista.y += passo[e.key][1];
        presto();
      } else if (e.key === "+" || e.key === "-") zoom(t.clientWidth / 2, t.clientHeight / 2, e.key === "+" ? 1.25 : 0.8);
    });
  }

  // ---- file -------------------------------------------------------------------------------------
  #nome(): string {
    return nomeFile(this.#titoli.titolo || "tavola");
  }
  #dxf(): void {
    try {
      scaricaFile(`${this.#nome()}.dxf`, this.c.piante.dxf(), "application/dxf");
    } catch (e) {
      avviso(`DXF non creato: ${messaggioErrore(e)}`, "errore");
    }
  }
  async #pdf(): Promise<void> {
    try {
      const p = new PittorePdf(this.#formato);
      disegna(this.#tavola(), p);
      scaricaFile(`${this.#nome()}.pdf`, await p.file(this.#titoli.titolo));
    } catch (e) {
      avviso(`PDF non creato: ${messaggioErrore(e)}`, "errore");
    }
  }
  #png(): void {
    const f = this.#formato;
    // 200 punti per pollice, meno sui fogli grandi: oltre certe misure i browser non danno l'immagine
    const k = Math.min(200 / 25.4, 8000 / f.larga);
    const a = h("canvas");
    a.width = Math.round(f.larga * k);
    a.height = Math.round(f.alta * k);
    const g = a.getContext("2d")!;
    g.fillStyle = "#fff";
    g.fillRect(0, 0, a.width, a.height);
    g.setTransform(k, 0, 0, k, 0, 0);
    disegna(this.#tavola(), new PittoreCanvas(g, k));
    a.toBlob((b) => {
      if (b) scaricaFile(`${this.#nome()}.png`, b);
      else avviso("PNG non creato: l'immagine è troppo grande.", "errore");
    }, "image/png");
  }
}
