import {
  Avanzamenti, mancaPer, type NomeAggancio, type Passo, passiSenzaPermesso, type Percorso, percorso, PERCORSI, type StatoGuida,
} from "../dati/guide";
import { quanti } from "../dati/modello";
import { avviso, pulsante } from "../ui/comuni";
import { h, plurale, sostituisci } from "../ui/dom";
import type { Contesto, Pannello } from "./contesto";

/** Quanto si aspetta un comando che ancora non c'è prima di dire che manca: un elenco può arrivare dal server. */
const ATTESA = 4000;
const segnali = new Set<(nome: string) => void>();
/** Un'azione che la guida non può vedere da sé (comandi che stanno in AURA, fuori dal visualizzatore). */
export function segnalaGuida(nome: "viewpoint"): void {
  for (const f of segnali) f(nome);
}

function trova(n: NomeAggancio): HTMLElement | null {
  const visibile = (e: HTMLElement) => e.isConnected && e.getClientRects().length > 0;
  const diretto = [...document.querySelectorAll<HTMLElement>(`[data-guida="${n}"]`)].find(visibile);
  // una voce sta in un gruppo della barra: finché il gruppo è chiuso si indica quello
  return diretto ?? (n.startsWith("voce-") ? document.querySelector<HTMLElement>(`.voce-barra[data-voci~="${n.slice(5)}"]`) : null);
}

/** «Guide»: l'elenco dei percorsi e, sopra a tutto, il riquadro del passo in corso con il contorno del comando da toccare. */
export class PannelloGuide implements Pannello {
  readonly id = "guide";
  readonly titolo = "Guide";
  readonly elemento = h("div", { class: "pannello-corpo" });
  readonly #avanzamenti = new Avanzamenti();
  #corso: Corso | null = null;

  constructor(private readonly c: Contesto) {
    c.scena.su("modelli", () => { if (this.c.aperto() === this.id) this.#disegna(); });
  }
  mostra(): void {
    this.#disegna();
  }
  #disegna(): void {
    const modelli = this.c.scena.modelli.size;
    sostituisci(this.elemento,
      h("p", { class: "nota" }, "Un passo alla volta, sui comandi veri: la guida va avanti quando l'azione è fatta. Si può lasciare e riprendere."),
      this.#corso && h("div", { class: "azioni" }, h("strong", null, `In corso: ${this.#corso.percorso.titolo}`), pulsante({ testo: "Lascia", tipo: "testo", su: () => { this.#corso?.lascia(); this.#disegna(); } })),
      h("ul", { class: "elenco percorsi" }, PERCORSI.map((p) => {
        const a = this.#avanzamenti.di(p.id);
        const manca = mancaPer(p, modelli);
        const senza = passiSenzaPermesso(p, this.c.puoScrivere()).length;
        const k = a ? p.passi.findIndex((x) => x.id === a.passo) : 0;
        const corso = this.#corso?.percorso === p;
        const riprende = !!a && !a.finito && k > 0 && !corso;
        const vai = (da: string | null, testo: string, tipo: "tonale" | "testo") => {
          const b = pulsante({ testo, tipo, disabilitato: !!manca, su: () => this.avvia(p, da) });
          b.setAttribute("aria-label", `${testo}: ${p.titolo}`);
          b.dataset.percorso = p.id;
          return b;
        };
        return h("li", { class: "percorso" },
          h("div", null, h("strong", null, p.titolo), a?.finito && !corso && h("span", { class: "etichetta" }, "fatta"),
            h("p", { class: "nota" }, p.descrizione),
            manca && h("p", { class: "nota avvertenza" }, manca),
            senza > 0 && h("p", { class: "nota" }, `${plurale(senza, "passo", "passi")} da saltare: chiedono il permesso «Usa».`),
            riprende && h("p", { class: "nota" }, `Lasciata al passo ${k + 1} di ${p.passi.length}.`)),
          !corso && h("div", { class: "azioni" }, riprende ? [vai(a!.passo, "Riprendi", "tonale"), vai(null, "Da capo", "testo")] : vai(null, a?.finito ? "Rifalla" : "Inizia", "tonale")));
      })));
  }
  avvia(p: Percorso, da: string | null = null): void {
    this.#corso?.lascia();
    this.#corso = new Corso(this.c, p, da, {
      segna: (passo, finito) => this.#avanzamenti.segna(p.id, { passo, finito }),
      chiuso: () => { this.#corso = null; if (this.c.aperto() === this.id) this.#disegna(); },
      elenco: () => this.c.apri(this.id),
    });
    if (this.c.aperto() === this.id) this.#disegna();
  }
  /** Per nome: la usa chi vuole aprire una guida da un altro punto. */
  avviaPer(id: string): void {
    const p = percorso(id);
    if (p && !mancaPer(p, this.c.scena.modelli.size)) this.avvia(p);
  }
}

/** Un percorso in corso: guarda lo stato, sposta il contorno, passa al passo dopo. */
class Corso {
  #k = 0;
  #prima!: StatoGuida;
  #usato = false;
  #segnale = "";
  /** tornati indietro: il passo può essere già fatto e non deve scappare avanti */
  #fermo = false;
  #dal = 0;
  #saltati: string[] = [];
  #finito = false;
  #descritto: HTMLElement | null = null;
  #orologio = 0;

  #contorno = h("div", { class: "guida-contorno", hidden: true, "aria-hidden": "true" });
  #conto = h("p", { class: "nota" });
  #titolo = h("h2", { id: "guida-titolo" });
  #testo = h("p", { id: "guida-testo" });
  #nota = h("p", { class: "nota" });
  #indietro = pulsante({ testo: "Indietro", tipo: "testo", su: () => this.#vai(this.#k - 1, true) });
  #trova = pulsante({ testo: "Vai al comando", tipo: "testo", titolo: "Porta la tastiera sul comando da usare", su: () => this.#porta() });
  #avanti = pulsante({ testo: "Salta", tipo: "contorno", su: () => this.#procede() });
  #altre = pulsante({ testo: "Altre guide", tipo: "testo", su: () => { this.lascia(); this.come.elenco(); } });
  #riquadro = h("section", { class: "guida", role: "dialog", "aria-modal": "false", "aria-labelledby": "guida-titolo", "aria-describedby": "guida-testo", tabindex: "-1",
    onkeydown: (e: KeyboardEvent) => {
      e.stopPropagation(); // le scorciatoie del modello non valgono mentre si usa la guida
      if (e.key === "Escape") this.lascia();
    } },
  h("div", { class: "guida-testa" }, this.#conto, pulsante({ icona: "chiudi", titolo: "Lascia la guida: si può riprendere", su: () => this.lascia() })),
  h("div", { class: "guida-testo", "aria-live": "polite" }, this.#titolo, this.#testo, this.#nota),
  h("div", { class: "guida-azioni" }, this.#indietro, this.#trova, this.#altre, this.#avanti));

  readonly #suUso = (e: Event) => this.#uso(e);
  readonly #suSposta = () => this.#sistema();
  readonly #suSegnale = (n: string) => { this.#segnale = n; this.#guarda(); };

  constructor(private readonly c: Contesto, readonly percorso: Percorso, da: string | null,
    private readonly come: { segna: (passo: string, finito: boolean) => void; chiuso: () => void; elenco: () => void }) {
    document.body.append(this.#contorno, this.#riquadro);
    for (const t of ["click", "change", "keydown"]) document.addEventListener(t, this.#suUso, true);
    addEventListener("resize", this.#suSposta);
    document.addEventListener("scroll", this.#suSposta, true);
    segnali.add(this.#suSegnale);
    this.#vai(Math.max(0, this.percorso.passi.findIndex((x) => x.id === da)), false);
    this.#orologio = window.setInterval(() => this.#guarda(), 200);
    this.#riquadro.focus({ preventScroll: true });
  }
  get #passo(): Passo {
    return this.percorso.passi[this.#k];
  }
  lascia(): void {
    clearInterval(this.#orologio);
    for (const t of ["click", "change", "keydown"]) document.removeEventListener(t, this.#suUso, true);
    removeEventListener("resize", this.#suSposta);
    document.removeEventListener("scroll", this.#suSposta, true);
    segnali.delete(this.#suSegnale);
    this.#descrivi(null);
    const aveva = this.#riquadro.contains(document.activeElement);
    this.#riquadro.remove();
    this.#contorno.remove();
    this.come.chiuso();
    if (aveva) document.querySelector<HTMLElement>('[data-guida="voce-guide"]')?.focus();
  }

  #stato(): StatoGuida {
    const { scena, motore, sezioni, misure } = this.c;
    const { posizione: p, bersaglio: b, zoom } = motore.camera();
    const d = [b[0] - p[0], b[1] - p[1], b[2] - p[2]];
    const l = Math.hypot(...d) || 1;
    const lente = scena.colorazioneScelta?.lente ?? null;
    let vociSpente = 0;
    for (const s of scena.vociSpente.values()) vociSpente += s.size;
    return {
      pannello: this.c.aperto(), modelli: scena.modelli.size, sguardo: [d[0] / l, d[1] / l, d[2] / l], distanza: l / (zoom || 1),
      scelti: quanti(scena.selezione), isolati: scena.isolati ? quanti(scena.isolati) : 0, nascosti: quanti(scena.nascosti), vociSpente, primoPiano: !!scena.primoPiano,
      sezioni: sezioni.elenco.length, posizioni: sezioni.elenco.length ? JSON.stringify(sezioni.dati()) : "", strumento: misure.attiva,
      misure: misure.voci().length, volume: misure.volume.valore,
      lente: lente && { id: lente.id, regole: lente.dati.regole.length, altri: JSON.stringify(lente.dati.altri) },
    };
  }
  #vai(k: number, fermo: boolean): void {
    if (k < 0) return;
    if (k >= this.percorso.passi.length) return this.#fine();
    this.#k = k;
    this.#fermo = fermo;
    this.#finito = false;
    this.#usato = false;
    this.#segnale = "";
    this.#dal = performance.now();
    this.#prima = this.#stato();
    const p = this.#passo;
    this.come.segna(p.id, false);
    this.#conto.textContent = `${this.percorso.titolo} · passo ${k + 1} di ${this.percorso.passi.length}`;
    this.#titolo.textContent = p.titolo;
    this.#testo.textContent = p.testo;
    this.#nota.textContent = "";
    this.#bottone(this.#indietro, k > 0);
    this.#bottone(this.#altre, false);
    this.#guarda();
  }
  /** Un pulsante che sparisce non deve portarsi via la tastiera. */
  #bottone(b: HTMLButtonElement, si: boolean): void {
    if (b.hidden === !si) return;
    if (!si && document.activeElement === b) this.#riquadro.focus({ preventScroll: true });
    b.hidden = !si;
  }
  #procede(): void {
    if (this.#finito) return this.lascia();
    this.#vai(this.#k + 1, false);
  }
  #salta(perche: string): void {
    this.#saltati.push(this.#passo.titolo);
    avviso(`Passo «${this.#passo.titolo}» saltato: ${perche}`);
    this.#vai(this.#k + 1, false);
  }
  #fine(): void {
    this.#finito = true;
    this.come.segna(this.percorso.passi[0].id, true);
    this.#contorno.hidden = true;
    this.#descrivi(null);
    this.#conto.textContent = this.percorso.titolo;
    this.#titolo.textContent = "Guida finita";
    this.#testo.textContent = this.#saltati.length
      ? `${plurale(this.#saltati.length, "passo saltato", "passi saltati")} perché qui non si ${this.#saltati.length === 1 ? "poteva" : "potevano"} fare: ${this.#saltati.join(", ")}.`
      : "Hai fatto tutti i passi.";
    this.#nota.textContent = "";
    this.#bottone(this.#indietro, false);
    this.#bottone(this.#trova, false);
    this.#bottone(this.#altre, true);
    this.#etichetta("Chiudi", "pieno");
    this.#posa(null);
  }
  #etichetta(testo: string, tipo: "contorno" | "pieno"): void {
    if (this.#avanti.innerText !== testo) this.#avanti.querySelector("span")!.textContent = testo;
    this.#avanti.classList.toggle("pieno", tipo === "pieno");
    this.#avanti.classList.toggle("contorno", tipo === "contorno");
  }

  // ---- che cosa è successo -------------------------------------------------------------------------------
  #uso(e: Event): void {
    if (this.#finito || !e.isTrusted) return;
    const p = this.#passo;
    const t = e.target as HTMLElement;
    const dove = p.aggancio && trova(p.aggancio);
    if (!dove || !dove.contains(t)) return;
    const campi = "input:not([type=checkbox]), select, textarea";
    if (e.type === "click") {
      if (t.matches(campi) || !t.closest("button, a, label, summary, [role=treeitem], [role=option], [role=tab], canvas")) return;
      if (t.closest<HTMLButtonElement>("button")?.disabled) return;
    } else if (e.type === "keydown") {
      // alberi ed elenchi si usano con le frecce, l'invio e lo spazio
      if (!t.matches("[role=tree], [role=listbox]") || !["ArrowDown", "ArrowUp", "Enter", " "].includes((e as KeyboardEvent).key)) return;
    } else if (!t.matches("input, select, textarea")) return;
    this.#usato = true;
    setTimeout(() => this.#guarda(), 0); // prima lavora il comando
  }
  #fatto(): boolean {
    const p = this.#passo;
    const f = p.fatto;
    switch (f.tipo) {
      case "stato":
        return f.prova(this.#stato(), this.#prima);
      case "uso":
        return this.#usato;
      case "scritto": {
        const e = p.aggancio && trova(p.aggancio);
        const campi = e ? (e.matches("input") ? [e] : [...e.querySelectorAll("input[type=text], input[type=search]")]) : [];
        return campi.some((x) => (x as HTMLInputElement).value.trim().length >= 3);
      }
      case "appare":
        return !!trova(f.aggancio);
      case "segnale":
        return this.#segnale === f.nome;
      case "letto":
        return false;
    }
  }
  #guarda(): void {
    if (this.#finito || !this.#riquadro.isConnected) return;
    const p = this.#passo;
    const manca = mancaPer(this.percorso, this.c.scena.modelli.size);
    if (manca) {
      this.#dice(manca);
      this.#dal = performance.now();
      this.#prima = this.#stato();
      return this.#sistema(null);
    }
    if (p.usa && !this.c.puoScrivere()) return this.#fermo ? this.#dice("Serve il permesso «Usa»: questo passo si può solo leggere.") : this.#salta("serve il permesso «Usa» sulla voce BIM.");
    const fatto = this.#fatto();
    if (fatto && !this.#fermo) return this.#vai(this.#k + 1, false);
    const chiuso = !!p.pannello && this.c.aperto() !== p.pannello;
    const dove = chiuso ? trova(`voce-${p.pannello!}` as NomeAggancio) : p.aggancio && trova(p.aggancio);
    if (p.aggancio && !dove) {
      if (this.#fermo) this.#dice("Il comando adesso non c'è: vai avanti o torna indietro.");
      else if (performance.now() - this.#dal > ATTESA) return this.#salta("il comando adesso non c'è, o in questa installazione manca ancora.");
    } else {
      this.#dal = performance.now(); // si conta da quando il comando manca
      const gruppo = dove?.dataset.voci?.includes(" ") ? dove.innerText.trim() : "";
      this.#dice(chiuso ? "Il pannello è chiuso: riaprilo dal pulsante indicato." : fatto ? "Già fatto."
        : gruppo ? `Sta nel gruppo «${gruppo}»: premilo, poi scegli la linguetta.` : "");
    }
    this.#etichetta(p.fatto.tipo === "letto" || fatto ? "Avanti" : "Salta", p.fatto.tipo === "letto" || fatto ? "pieno" : "contorno");
    this.#sistema(dove);
  }
  #dice(t: string): void {
    if (this.#nota.textContent !== t) this.#nota.textContent = t;
  }

  // ---- dove ------------------------------------------------------------------------------------------------
  #dove: HTMLElement | null = null;
  #portato: HTMLElement | null = null;
  /** Contorno sul comando e riquadro accanto; senza argomento rifà i conti sul comando di prima. */
  #sistema(dove: HTMLElement | null = this.#dove): void {
    if (this.#finito) return;
    this.#dove = dove;
    this.#descrivi(dove);
    this.#bottone(this.#trova, !!dove);
    if (!dove?.isConnected) {
      this.#contorno.hidden = true;
      return this.#posa(null);
    }
    // appena arrivati sul passo il pannello può ancora crescere e spingere giù il comando; poi comanda chi scorre
    if (this.#portato !== dove || performance.now() - this.#dal < 1200) {
      this.#portato = dove;
      const r = dove.getBoundingClientRect();
      if (r.top < 0 || r.bottom > innerHeight || r.left < 0 || r.right > innerWidth) dove.scrollIntoView({ block: "nearest", inline: "nearest" });
    }
    const r = dove.getBoundingClientRect();
    const a = { x: Math.max(3, r.left - 4), y: Math.max(3, r.top - 4), b: Math.min(innerWidth - 3, r.right + 4), c: Math.min(innerHeight - 3, r.bottom + 4) };
    Object.assign(this.#contorno.style, { left: `${a.x}px`, top: `${a.y}px`, width: `${Math.max(0, a.b - a.x)}px`, height: `${Math.max(0, a.c - a.y)}px` });
    this.#contorno.hidden = false;
    this.#posa({ x: a.x, y: a.y, b: a.b, c: a.c });
  }
  #posa(t: { x: number; y: number; b: number; c: number } | null): void {
    const e = this.#riquadro;
    const [w, hh] = [e.offsetWidth, e.offsetHeight];
    const [W, H, m] = [innerWidth, innerHeight, 10];
    const libero = (x: number, y: number) => x >= m && y >= m && x + w <= W - m && y + hh <= H - m;
    const metti = (x: number, y: number) => Object.assign(e.style, { left: `${Math.max(m, Math.min(W - w - m, x))}px`, top: `${Math.max(m, Math.min(H - hh - m, y))}px` });
    if (!t) return void metti((W - w) / 2, H - hh - 130);
    const grande = (t.b - t.x) * (t.c - t.y) > W * H * 0.3;
    if (!grande && W >= 760) {
      for (const [x, y] of [[t.b + m, t.y], [t.x - w - m, t.y], [t.x, t.c + m], [t.x, t.y - hh - m]] as const) {
        const yy = Math.max(m, Math.min(H - hh - m, y));
        const xx = y === t.y ? x : Math.max(m, Math.min(W - w - m, x));
        const sopra = xx < t.b && xx + w > t.x && yy < t.c && yy + hh > t.y;
        if (libero(xx, yy) && !sopra) return void metti(xx, yy);
      }
    }
    // un comando grande come il modello: in un angolo; sul telefono sopra o sotto, mai sul comando del pannello
    if (grande && W >= 760) return void metti(t.b - w - m, t.y + 60);
    metti((W - w) / 2, (t.y + t.c) / 2 > H / 2 ? Math.max(m, t.y - hh - m) : Math.min(H - hh - m, t.c + m));
  }
  /** Chi arriva sul comando con un lettore di schermo sente anche il testo del passo. */
  #descrivi(e: HTMLElement | null): void {
    if (this.#descritto === e) return;
    if (this.#descritto?.getAttribute("aria-describedby") === "guida-testo") this.#descritto.removeAttribute("aria-describedby");
    this.#descritto = e;
    if (e && !e.hasAttribute("aria-describedby")) e.setAttribute("aria-describedby", "guida-testo");
  }
  #porta(): void {
    const e = this.#dove;
    if (!e) return;
    const a = "button:not(:disabled), input:not([type=file]), select, a[href], [tabindex='0']";
    e.scrollIntoView({ block: "nearest", inline: "nearest" });
    (e.matches(a) ? e : e.querySelector<HTMLElement>(a))?.focus();
  }
}
