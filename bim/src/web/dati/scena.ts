import type { DatiLente, ElementoScelto, RiferimentoElemento } from "../tipi";
import { SPENTE_ALL_APERTURA } from "./classi_it";
import { aggiungi, type Insieme, type Modello, vuoto } from "./modello";

/** Aspetto di un elemento: colore proprio se null, trasparente se `fantasma`. */
export interface Stile {
  colore: string | null;
  opacita: number;
}
const codice = (s: Stile): string => `${s.colore ?? ""}|${s.opacita}`;

/** Ciò che la scena chiede al motore 3D (l'adattatore): sola differenza fra prima e dopo. */
export interface Disegno {
  mostra(modello: string, id: number[], visibile: boolean): Promise<void>;
  stile(modello: string, id: number[], stile: Stile | null): Promise<void>;
  ridisegna(): Promise<void>;
}

export interface VoceLegenda {
  etichetta: string;
  colore: string;
  elementi: Insieme;
  quanti: number;
  /** sotto 1 lascia vedere ciò che sta dietro */
  opacita?: number;
}
/** Pochi elementi in primo piano: colori propri, sempre visibili, il resto in trasparenza. */
export interface PrimoPiano {
  voci: VoceLegenda[];
  /** ciò che si rimette tornando alla vista normale */
  prima: { fuoco: Insieme | null; colorazione: Colorazione | null };
}
export interface Colorazione {
  origine: string;
  titolo: string;
  voci: VoceLegenda[];
  /** aspetto di chi non è in nessuna voce (lenti); opacità 0 = non si vede */
  altri?: Stile | null;
  /** la lente da cui vengono i colori (dati/lenti.ts) */
  lente?: LenteAttiva | null;
}
/** Ciò che la scena ricorda della lente: basta a ritrovarla e a rifarla uguale. */
export interface LenteAttiva {
  /** id di bim_lenti o di una lente pronta; null = non salvata */
  id: string | null;
  titolo: string;
  dati: DatiLente;
}

/** I due elementi di un'interferenza. */
export const COPPIA = ["#e5484d", "#257de0"] as const;
export const COLORE_SELEZIONE = "#ff8f00";
const OPACITA_FANTASMA = 0.1;

const sparisce = (c: Colorazione | null): boolean => !!c && (c.altri?.opacita === 0 || c.voci.some((v) => v.opacita === 0));

type Evento = "modelli" | "visibilita" | "selezione" | "colori";

/**
 * Stato unico di ciò che si vede: classi spente, elementi nascosti, isolati, fantasma, colori e
 * selezione. Ogni comando cambia lo stato; `applica` calcola il risultato per elemento e manda al
 * motore solo ciò che è cambiato. Così i comandi si combinano senza sorprese (riaccendere una classe
 * non fa ricomparire un elemento nascosto a mano, e così via).
 */
export class Scena {
  readonly modelli = new Map<string, Modello>();
  readonly modelliSpenti = new Set<string>();
  readonly vociSpente = new Map<string, Set<number>>();
  nascosti: Insieme = new Map();
  isolati: Insieme | null = null;
  selezione: Insieme = new Map();
  /** elementi che restano pieni quando il resto è trasparente */
  fuoco: Insieme | null = null;
  colorazione: Colorazione | null = null;
  primoPiano: PrimoPiano | null = null;
  /** visibili anche se la classe o il modello sono spenti, finché non si tocca la visibilità */
  forzati: Insieme | null = null;

  readonly #visti = new Map<string, Uint8Array>();
  readonly #stili = new Map<string, Map<number, string>>();
  readonly #ascolto = new Map<Evento, Set<() => void>>();
  #coda: Promise<void> = Promise.resolve();
  #richiesto = false;
  /** elementi che la colorazione fa sparire: si calcolano una volta per colorazione */
  #spariti: { di: Colorazione; per: Map<string, Uint8Array> } | null = null;

  constructor(private readonly disegno: Disegno) {}

  su(evento: Evento, f: () => void): () => void {
    let s = this.#ascolto.get(evento);
    if (!s) this.#ascolto.set(evento, (s = new Set()));
    s.add(f);
    return () => s!.delete(f);
  }
  #avvisa(...eventi: Evento[]): void {
    for (const e of eventi) for (const f of this.#ascolto.get(e) ?? []) f();
  }

  // ---- modelli -------------------------------------------------------------------------------
  aggiungiModello(m: Modello): void {
    this.modelli.set(m.id, m);
    this.vociSpente.set(m.id, new Set(m.vociSpenteIniziali()));
    // il motore parte con tutto acceso
    this.#visti.set(m.id, new Uint8Array(m.elementi.length).fill(1));
    this.#stili.set(m.id, new Map());
    this.#avvisa("modelli", "visibilita");
    void this.applica();
  }
  togliModello(id: string): void {
    this.modelli.delete(id);
    this.modelliSpenti.delete(id);
    this.vociSpente.delete(id);
    this.#visti.delete(id);
    this.#stili.delete(id);
    this.#spariti?.per.delete(id);
    for (const s of [this.nascosti, this.isolati, this.selezione, this.fuoco, this.forzati]) s?.delete(id);
    if (this.isolati && vuoto(this.isolati)) this.isolati = null;
    if (this.fuoco && vuoto(this.fuoco)) this.fuoco = null;
    if (this.primoPiano) {
      for (const v of this.primoPiano.voci) v.elementi.delete(id);
      if (this.primoPiano.voci.every((v) => vuoto(v.elementi))) this.#togliPrimoPiano();
    }
    if (this.colorazione) for (const v of this.colorazione.voci) v.elementi.delete(id);
    this.#avvisa("modelli", "visibilita", "selezione", "colori");
  }
  accendiModello(id: string, acceso: boolean): void {
    if (acceso) this.modelliSpenti.delete(id);
    else this.modelliSpenti.add(id);
    this.forzati = null;
    this.#cambiata();
  }

  // ---- classi --------------------------------------------------------------------------------
  spegniVoci(modello: string, voci: Iterable<number>): void {
    const s = this.vociSpente.get(modello);
    if (!s) return;
    for (const v of voci) s.add(v);
    this.forzati = null;
    this.#cambiata();
  }
  /** Accende le voci con ciò che serve a vederle: le parti di un insieme e l'insieme che le contiene. */
  accendiVoci(modello: string, voci: Iterable<number>): void {
    const m = this.modelli.get(modello);
    const s = this.vociSpente.get(modello);
    if (!m || !s) return;
    for (const v of voci) {
      s.delete(v);
      if (!s.size) break;
      for (const i of m.voci[v].elementi) {
        for (const k of m.insiemiDi.get(i) ?? []) if (m.voceDi[k] >= 0) s.delete(m.voceDi[k]);
        for (const k of m.contenutoDi.get(i) ?? []) s.delete(m.voceDi[k]);
      }
    }
    this.#cambiata();
  }
  soloVoci(scelte: Map<string, number[]>): void {
    for (const [id, m] of this.modelli) {
      this.vociSpente.set(id, new Set(m.voci.keys()));
      if (scelte.has(id)) this.modelliSpenti.delete(id);
    }
    // «Solo questa» deve far vedere proprio quella classe, anche dopo un isolamento
    this.#togliPrimoPiano();
    this.isolati = null;
    this.nascosti = new Map();
    for (const [id, voci] of scelte) this.accendiVoci(id, voci);
    this.#cambiata();
  }
  tutteLeVoci(accese: boolean): void {
    this.forzati = null;
    for (const [id, m] of this.modelli) {
      this.vociSpente.set(id, accese ? new Set() : new Set(m.voci.keys()));
      if (accese) this.modelliSpenti.delete(id);
    }
    this.#cambiata();
  }

  // ---- elementi ------------------------------------------------------------------------------
  espandi(s: Insieme): Insieme {
    const r: Insieme = new Map();
    for (const [id, x] of s) {
      const m = this.modelli.get(id);
      if (m) r.set(id, m.disegnabili(x));
    }
    return r;
  }
  isola(s: Insieme): void {
    this.#togliPrimoPiano();
    this.isolati = this.espandi(s);
    // un elemento isolato si deve vedere anche se la sua classe era spenta
    for (const [id, x] of this.isolati) {
      const m = this.modelli.get(id)!;
      this.modelliSpenti.delete(id);
      const voci = new Set<number>();
      for (const i of x) {
        voci.add(m.voceDi[i]);
        this.nascosti.get(id)?.delete(i);
      }
      const spente = this.vociSpente.get(id)!;
      // isolando un piano i locali restano spenti: si accendono solo se si è chiesto di vedere proprio quelli
      const vuoti = (v: number) => SPENTE_ALL_APERTURA.has(m.voci[v].classe);
      const soloVuoti = [...voci].every(vuoti);
      this.accendiVoci(id, [...voci].filter((v) => spente.has(v) && (soloVuoti || !vuoti(v))));
    }
    this.#cambiata();
  }
  nascondi(s: Insieme): void {
    for (const [id, x] of this.espandi(s)) for (const i of x) {
      aggiungi(this.nascosti, id, i);
      this.forzati?.get(id)?.delete(i);
    }
    this.seleziona(new Map());
    this.#cambiata();
  }
  mostraTutto(): void {
    this.#togliPrimoPiano();
    this.nascosti = new Map();
    this.isolati = null;
    this.fuoco = null;
    this.modelliSpenti.clear();
    for (const [id, m] of this.modelli) this.vociSpente.set(id, new Set(m.vociSpenteIniziali()));
    this.#cambiata();
  }
  fantasma(s: Insieme | null): void {
    this.#togliPrimoPiano();
    this.fuoco = s && !vuoto(s) ? this.espandi(s) : null;
    this.#cambiata();
  }
  seleziona(s: Insieme): void {
    this.selezione = s;
    this.#avvisa("selezione");
    void this.applica();
  }
  colora(c: Colorazione | null): void {
    if (this.primoPiano) {
      this.#togliPrimoPiano();
      this.#avvisa("visibilita");
    }
    const spariva = sparisce(this.colorazione);
    this.colorazione = c;
    if (spariva || sparisce(c)) this.#avvisa("visibilita");
    this.#avvisa("colori");
    void this.applica();
  }
  /** I colori scelti, anche mentre un primo piano li copre. */
  get colorazioneScelta(): Colorazione | null {
    return this.primoPiano ? this.primoPiano.prima.colorazione : this.colorazione;
  }
  #sparito(m: Modello, i: number): boolean {
    const c = this.colorazione;
    if (!sparisce(c)) return false;
    if (this.#spariti?.di !== c) this.#spariti = { di: c!, per: new Map() };
    let x = this.#spariti!.per.get(m.id);
    if (!x) {
      x = new Uint8Array(m.elementi.length).fill(c!.altri?.opacita === 0 ? 1 : 0);
      for (const v of c!.voci) for (const k of v.elementi.get(m.id) ?? []) x[k] = v.opacita === 0 ? 1 : 0;
      this.#spariti!.per.set(m.id, x);
    }
    return x[i] === 1;
  }
  /**
   * Primo piano di alcuni elementi. L'aspetto di prima (colori, trasparenze) torna con `vistaNormale`;
   * le classi spente restano spente: gli elementi si vedono perché sono `forzati`.
   */
  mostraInPrimoPiano(voci: VoceLegenda[]): void {
    const prima = this.primoPiano?.prima ?? { fuoco: this.fuoco, colorazione: this.colorazione };
    const tutti: Insieme = new Map();
    const larghe = voci.map((v) => ({ ...v, elementi: this.espandi(v.elementi) }));
    for (const v of larghe) for (const [id, x] of v.elementi) for (const i of x) aggiungi(tutti, id, i);
    this.primoPiano = { voci: larghe, prima };
    this.forzati = tutti;
    this.fuoco = tutti;
    this.colorazione = { origine: "primo-piano", titolo: "elementi in primo piano", voci: larghe };
    this.selezione = new Map();
    this.#avvisa("selezione", "colori");
    this.#cambiata();
  }
  vistaNormale(): void {
    this.#togliPrimoPiano();
    this.#avvisa("selezione");
    this.#cambiata();
  }
  #togliPrimoPiano(): void {
    this.forzati = null;
    if (!this.primoPiano) return;
    const { prima } = this.primoPiano;
    this.primoPiano = null;
    this.fuoco = prima.fuoco;
    this.colorazione = prima.colorazione;
    this.#avvisa("colori");
  }
  /** Gli elementi di cui si sta parlando: la scelta, o altrimenti il primo piano. */
  inEsame(): Insieme {
    if (!vuoto(this.selezione) || !this.primoPiano) return this.selezione;
    return this.forzati ?? this.fuoco ?? this.selezione;
  }
  /** Dopo aver cambiato lo stato da fuori (viste salvate). */
  aggiornata(): void {
    this.#avvisa("modelli", "selezione", "colori");
    this.#cambiata();
  }

  #cambiata(): void {
    this.#avvisa("visibilita");
    void this.applica();
  }

  visibile(m: Modello, i: number): boolean {
    if (!m.geometria[i]) return false;
    if (this.forzati?.get(m.id)?.has(i)) return true;
    if (this.modelliSpenti.has(m.id)) return false;
    const spente = this.vociSpente.get(m.id)!;
    if (spente.size) {
      if (spente.has(m.voceDi[i])) return false;
      const insiemi = m.insiemiDi.get(i);
      if (insiemi) for (const k of insiemi) if (m.voceDi[k] >= 0 && spente.has(m.voceDi[k])) return false;
    }
    if (this.nascosti.get(m.id)?.has(i)) return false;
    if (this.isolati && !this.isolati.get(m.id)?.has(i)) return false;
    return !this.#sparito(m, i);
  }
  /** id dei Fragments visibili adesso (per sezioni e piante). */
  idVisibili(modello: string): number[] {
    const m = this.modelli.get(modello);
    if (!m) return [];
    const r: number[] = [];
    for (let i = 0; i < m.elementi.length; i++) if (this.visibile(m, i)) r.push(m.elementi[i].id);
    return r;
  }
  contaVisibili(): { visibili: number; totale: number } {
    let visibili = 0;
    let totale = 0;
    for (const m of this.modelli.values()) {
      for (let i = 0; i < m.elementi.length; i++) {
        if (!m.geometria[i]) continue;
        totale++;
        if (this.visibile(m, i)) visibili++;
      }
    }
    return { visibili, totale };
  }

  /** Le richieste ravvicinate si fondono in una; la promessa finisce quando il disegno è a posto. */
  applica(): Promise<void> {
    if (!this.#richiesto) {
      this.#richiesto = true;
      this.#coda = this.#coda.catch(() => undefined).then(async () => {
        await Promise.resolve();
        this.#richiesto = false;
        await this.#applica();
      });
    }
    return this.#coda;
  }

  async #applica(): Promise<void> {
    const lavori: Promise<void>[] = [];
    const colori = new Map<string, Map<number, string>>();
    for (const v of this.colorazione?.voci ?? []) {
      for (const [id, x] of v.elementi) {
        let c = colori.get(id);
        if (!c) colori.set(id, (c = new Map()));
        for (const i of x) c.set(i, codice({ colore: v.colore, opacita: v.opacita ?? 1 }));
      }
    }
    const scelti = this.espandi(this.selezione);
    for (const [id, m] of this.modelli) {
      const visti = this.#visti.get(id)!;
      const accendi: number[] = [];
      const spegni: number[] = [];
      for (let i = 0; i < visti.length; i++) {
        if (!m.geometria[i]) continue;
        const v = this.visibile(m, i) ? 1 : 0;
        if (v === visti[i]) continue;
        visti[i] = v;
        (v ? accendi : spegni).push(m.elementi[i].id);
      }
      if (spegni.length) lavori.push(this.disegno.mostra(id, spegni, false));
      if (accendi.length) lavori.push(this.disegno.mostra(id, accendi, true));

      const nuovi = new Map<number, string>();
      const colore = colori.get(id);
      const scelta = scelti.get(id);
      const fuoco = this.fuoco ? this.fuoco.get(id) ?? new Set<number>() : null;
      if (fuoco) {
        const trasparente = codice({ colore: null, opacita: OPACITA_FANTASMA });
        for (let i = 0; i < visti.length; i++) if (m.geometria[i] && !fuoco.has(i)) nuovi.set(i, trasparente);
      }
      const altri = this.colorazione?.altri;
      if (altri && altri.opacita > 0 && (altri.colore || altri.opacita < 1)) {
        const c = codice(altri);
        for (let i = 0; i < visti.length; i++) if (m.geometria[i] && (!fuoco || fuoco.has(i))) nuovi.set(i, c);
      }
      if (colore) {
        for (const [i, c] of colore) if (!fuoco || fuoco.has(i)) nuovi.set(i, c);
      }
      if (scelta) for (const i of scelta) nuovi.set(i, codice({ colore: COLORE_SELEZIONE, opacita: 1 }));

      const prima = this.#stili.get(id)!;
      const gruppi = new Map<string, number[]>();
      const metti = (c: string, i: number) => {
        const g = gruppi.get(c);
        if (g) g.push(m.elementi[i].id);
        else gruppi.set(c, [m.elementi[i].id]);
      };
      for (const i of prima.keys()) if (!nuovi.has(i)) metti("", i);
      for (const [i, c] of nuovi) if (prima.get(i) !== c) metti(c, i);
      this.#stili.set(id, nuovi);
      for (const [c, ids] of gruppi) {
        const [col, op] = c.split("|");
        lavori.push(this.disegno.stile(id, ids, c ? { colore: col || null, opacita: Number(op) } : null));
      }
    }
    await Promise.all(lavori);
    await this.disegno.ridisegna();
  }

  // ---- traduzioni ----------------------------------------------------------------------------
  daRiferimenti(r: RiferimentoElemento[]): Insieme {
    const s: Insieme = new Map();
    for (const { versione, guid } of r) {
      const i = this.modelli.get(versione)?.posizioneGuid(guid);
      if (i !== undefined) aggiungi(s, versione, i);
    }
    return s;
  }
  /** Da soli GUID (viewpoint BCF): si cercano in tutti i modelli aperti. */
  daGuid(guid: Iterable<string>): Insieme {
    const s: Insieme = new Map();
    for (const g of guid) {
      for (const m of this.modelli.values()) {
        const i = m.posizioneGuid(g);
        if (i !== undefined) aggiungi(s, m.id, i);
      }
    }
    return s;
  }
  elencoSelezione(massimo = 5000, scelta = this.selezione): ElementoScelto[] {
    const r: ElementoScelto[] = [];
    for (const [id, x] of scelta) {
      const m = this.modelli.get(id);
      if (!m) continue;
      for (const i of x) {
        if (r.length >= massimo) return r;
        const e = m.elementi[i];
        r.push({ versione: id, id: e.id, guid: e.guid, classe: e.classe, nome: m.nome(i) });
      }
    }
    return r;
  }
  guidDi(s: Insieme): string[] {
    const r: string[] = [];
    for (const [id, x] of s) {
      const m = this.modelli.get(id);
      if (m) for (const i of x) if (m.elementi[i].guid) r.push(m.elementi[i].guid);
    }
    return r;
  }
}
