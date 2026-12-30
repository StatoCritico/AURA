/** Salvataggio automatico di una tavola: un invio per volta, stato sempre dichiarato, niente sovrascritture alla cieca. */
import type { Foglio } from "./foglio";
import type { Tavola } from "./tavole_tipi";

export type StatoSalvataggio =
  | { fase: "salvata"; quando: Date | null }
  | { fase: "da_salvare" }
  | { fase: "salvo" }
  | { fase: "errore"; motivo: string }
  /** un altro ha modificato la tavola: si decide a mano */
  | { fase: "conflitto" };

export interface Invio { foglio: Foglio; titolo: string; numero: string }
export class Salvataggio {
  stato: StatoSalvataggio = { fase: "salvata", quando: null };
  #versione: string;
  #salvato: Invio;
  #ora: Invio;
  #timer: ReturnType<typeof setTimeout> | undefined;
  #inCorso: Promise<boolean> | null = null;
  #chiuso = false;

  constructor(
    tavola: Tavola, foglio: Foglio,
    private readonly invia: (dati: Invio & { aggiornato_il: string }) => Promise<Tavola>,
    private readonly suStato: (s: StatoSalvataggio, t: Tavola | null) => void,
    private readonly attesa = 2000,
    private readonly conflitto: (e: unknown) => boolean = (e) => (e as { stato?: number })?.stato === 409,
  ) {
    this.#versione = tavola.aggiornato_il;
    this.#salvato = this.#ora = { foglio, titolo: tavola.titolo, numero: tavola.numero };
  }
  get daSalvare(): boolean {
    const a = this.#ora, b = this.#salvato;
    return a.foglio !== b.foglio || a.titolo !== b.titolo || a.numero !== b.numero;
  }
  get ora(): Invio {
    return this.#ora;
  }
  segna(x: Partial<Invio>): void {
    this.#ora = { ...this.#ora, ...x };
    if (this.stato.fase === "conflitto" || this.#chiuso) return;
    clearTimeout(this.#timer);
    if (!this.daSalvare) {
      if (this.stato.fase === "da_salvare") this.#dici({ fase: "salvata", quando: null });
      return;
    }
    if (this.stato.fase !== "salvo") this.#dici({ fase: "da_salvare" });
    this.#timer = setTimeout(() => void this.salva(), this.attesa);
  }
  /** Salva subito ciò che manca; false se non è riuscito. */
  salva(): Promise<boolean> {
    clearTimeout(this.#timer);
    if (this.#inCorso) return this.#inCorso.then((ok) => (ok && this.daSalvare ? this.salva() : ok));
    if (this.stato.fase === "conflitto") return Promise.resolve(false);
    if (!this.daSalvare) return Promise.resolve(true);
    const mandato = this.#ora;
    this.#dici({ fase: "salvo" });
    this.#inCorso = this.invia({ ...mandato, aggiornato_il: this.#versione }).then((t) => {
      this.#versione = t.aggiornato_il;
      this.#salvato = mandato;
      this.#inCorso = null;
      this.#dici({ fase: "salvata", quando: new Date() }, t);
      if (this.daSalvare) this.segna({});
      return true;
    }, (e: unknown) => {
      this.#inCorso = null;
      this.#dici(this.conflitto(e) ? { fase: "conflitto" } : { fase: "errore", motivo: e instanceof Error ? e.message : String(e) });
      return false;
    });
    return this.#inCorso;
  }
  /** Non si salva più da qui (tavola chiusa o ricaricata). */
  chiudi(): void {
    this.#chiuso = true;
    clearTimeout(this.#timer);
  }
  #dici(s: StatoSalvataggio, t: Tavola | null = null): void {
    this.stato = s;
    if (!this.#chiuso) this.suStato(s, t);
  }
}
