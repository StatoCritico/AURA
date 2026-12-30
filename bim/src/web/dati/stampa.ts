/** Stampa di molte tavole: una per volta si legge il foglio, si calcolano i disegni, si fa il PDF e lo si manda al server, che alla fine
 *  li unisce (api/src/routers/bim_tavole.py). Nel browser resta sempre una tavola sola: duecento non pesano più di una.
 *  Una tavola che non riesce si segna con il motivo e si va avanti; si può riprendere con le sole mancanti. */
import { chiama, ErroreApi } from "../api";
import type { Avanzamento } from "../adattatore/finestre";
import type { DisegnoFinestra, Disegni, Finestra, Foglio } from "./foglio";
import { type Contorno, disegnaFoglio } from "./foglio_disegno";
import { titoloFinestra } from "./foglio_geometria";
import { caricaCaratteri, type OpzioniPdf, pdf } from "./foglio_pdf";
import { sha256 } from "./impronta";
import { PittoreCanvas } from "./tavola";

export type Calcola = (f: Finestra, avanzamento?: Avanzamento, segnale?: AbortSignal) => Promise<DisegnoFinestra>;
export interface Strumenti {
  calcola: Calcola;
  libera(): Promise<void>;
  /** avanzamento verso l'app */
  di(m: MessaggioStampa): void;
}
export interface OpzioniStampa {
  /** stampa già aperta con POST /tavole/stampe; se manca la apre (e alla fine unisce e scarica) da sé */
  stampa?: string;
  uscita?: "unico" | "serie" | "zip";
  nome?: string;
  titolo?: string;
  formato?: string | null;
  colori?: OpzioniPdf["colori"];
  spessori?: number;
  senza_segnalazioni?: boolean;
  filigrana?: string;
  non_approvata?: boolean;
  elenco?: boolean;
}
export interface MessaggioStampa {
  tipo: "stampa";
  fase: "tavola" | "disegno" | "finita" | "annullata" | "errore";
  fatte: number;
  totale: number;
  riuscite: number;
  stampa?: string;
  /** la tavola appena finita, o in corso */
  tavola?: string;
  numero?: string;
  testo?: string;
  quota?: number;
  errore?: string;
}
export interface TavolaApi {
  id: string; numero: string; titolo: string; aggiornato_il: string; foglio: Foglio; contorno: Contorno; ha_miniatura?: boolean;
}
interface StampaApi {
  id: string; scopo: string; opzioni: OpzioniStampa; stato: string; errore?: string | null;
  tavole: { tavola_id: string; stato: string }[]; file?: { nome: string }[];
}

const PEZZO = 4 * 1024 * 1024;
const id = encodeURIComponent;
export const json = async <T>(p: string, metodo = "GET", dati?: unknown, signal?: AbortSignal): Promise<T> => (await chiama(p, {
  method: metodo, signal, ...(dati === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(dati) }),
})).json() as Promise<T>;
export const annullato = (s?: AbortSignal): void => {
  if (s?.aborted) throw new DOMException("Annullato.", "AbortError");
};
const attendi = (ms: number, s?: AbortSignal): Promise<void> => new Promise((si) => {
  const t = setTimeout(si, ms);
  s?.addEventListener("abort", () => { clearTimeout(t); si(); }, { once: true });
});
/** Riprova da sé ciò che la rete interrompe: senza risposta, 5xx, troppe richieste. */
async function conPazienza<T>(f: () => Promise<T>, s?: AbortSignal): Promise<T> {
  for (let n = 1; ; n++) {
    try {
      return await f();
    } catch (e) {
      annullato(s);
      if (!(e instanceof ErroreApi) || !(e.stato === 0 || e.stato === 429 || e.stato >= 500) || n >= 4) throw e;
      await attendi(1500 * n * n, s);
      annullato(s);
    }
  }
}

/** I disegni di tutte le finestre di un foglio. */
export async function calcolaDisegni(foglio: Foglio, calcola: Calcola, avanzamento?: Avanzamento, segnale?: AbortSignal): Promise<Disegni> {
  const r: Disegni = new Map();
  for (const f of foglio.finestre) {
    if (f.soggetto.tipo === "vuota") continue;
    annullato(segnale);
    if (!f.versioni.length) throw new Error(`«${titoloFinestra(f)}» non ha un modello collegato.`);
    r.set(f.id, await calcola(f, avanzamento, segnale));
  }
  return r;
}

/** PNG piccolo della tavola, per l'elenco. */
export function miniatura(foglio: Foglio, disegni: Disegni, contorno: Contorno, larga = 420): string {
  const { carta } = foglio;
  const k = Math.min(larga / carta.larga, larga / carta.alta);
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.round(carta.larga * k));
  c.height = Math.max(1, Math.round(carta.alta * k));
  const g = c.getContext("2d")!;
  g.fillStyle = "#fff";
  g.fillRect(0, 0, c.width, c.height);
  g.setTransform(k, 0, 0, k, 0, 0);
  disegnaFoglio(foglio, disegni, contorno, new PittoreCanvas(g, k));
  return c.toDataURL("image/png");
}
const MASSIMA_MINIATURA = 300 * 1024;
/** Si salva per comodità: se non riesce la stampa va avanti lo stesso. */
async function salvaMiniatura(t: TavolaApi, disegni: Disegni): Promise<void> {
  try {
    const dati = miniatura(t.foglio, disegni, t.contorno);
    if (dati.length < MASSIMA_MINIATURA) await json(`/tavole/${id(t.id)}`, "PATCH", { miniatura: dati, aggiornato_il: t.aggiornato_il });
  } catch {
    /* la prossima volta */
  }
}

/** Manda un PDF a pezzi; se il server ha perso i primi si ricomincia. */
export async function mandaPdf(stampa: string, t: Pick<TavolaApi, "id" | "aggiornato_il">, dati: Uint8Array, segnale?: AbortSignal): Promise<void> {
  const impronta = await sha256(dati);
  for (let volta = 0; ; volta++) {
    try {
      for (let da = 0; da < dati.length; da += PEZZO) {
        annullato(segnale);
        const q = new URLSearchParams({ da: String(da), totale: String(dati.length), sha256: impronta, foglio_del: t.aggiornato_il });
        await conPazienza(() => chiama(`/tavole/stampe/${id(stampa)}/tavole/${id(t.id)}?${q}`, {
          method: "PUT", headers: { "Content-Type": "application/octet-stream" }, body: dati.subarray(da, da + PEZZO) as BodyInit, signal: segnale,
        }), segnale);
      }
      return;
    } catch (e) {
      if (volta > 0 || !(e instanceof ErroreApi) || e.stato !== 409 || !/ricominciare|rimandarlo/.test(e.message)) throw e;
    }
  }
}

export const opzioniPdf = (o: OpzioniStampa): OpzioniPdf => ({
  colori: o.colori, spessori: o.spessori, senzaSegnalazioni: o.senza_segnalazioni, formato: o.formato,
});

/** Disegna e manda le tavole indicate (o, riprendendo una stampa, quelle che mancano). La filigrana la mette il server, che conosce
 *  l'approvazione delle serie. Alla fine l'app chiede di unire i file; senza app lo si fa da qui. */
export async function eseguiStampa(tavole: string[], opzioni: OpzioniStampa, s: Strumenti, segnale: AbortSignal): Promise<void> {
  let fatte = 0;
  let riuscite = 0;
  let stampa: StampaApi | null = null;
  let voglio = tavole;
  const di = (fase: MessaggioStampa["fase"], altro: Partial<MessaggioStampa> = {}) =>
    s.di({ tipo: "stampa", fase, fatte, totale: voglio.length, riuscite, stampa: stampa?.id, ...altro });
  try {
    const daSola = !opzioni.stampa;
    stampa = opzioni.stampa ? await json<StampaApi>(`/tavole/stampe/${id(opzioni.stampa)}`, "GET", undefined, segnale)
      : await json<StampaApi>("/tavole/stampe", "POST", { tavole, opzioni: { ...opzioni, stampa: undefined } }, segnale);
    const aperta = stampa;
    const mancano = new Set(aperta.tavole.filter((t) => t.stato !== "fatta").map((t) => t.tavola_id));
    voglio = (tavole.length ? tavole : [...mancano]).filter((t) => mancano.has(t));
    await caricaCaratteri();
    const o = opzioniPdf(aperta.opzioni);
    for (const x of voglio) {
      annullato(segnale);
      let t: TavolaApi | null = null;
      try {
        t = await conPazienza(() => json<TavolaApi>(`/tavole/${id(x)}?stampa=${id(aperta.id)}`, "GET", undefined, segnale), segnale);
        const { numero, id: tavola } = t;
        const disegni = await calcolaDisegni(t.foglio, s.calcola, (testo, quota) => di("disegno", { tavola, numero, testo, quota }), segnale);
        const titolo = `${t.numero} – ${t.titolo}`;
        const dati = await pdf([{ foglio: t.foglio, disegni, contorno: t.contorno, titolo }], { ...o, titolo });
        await mandaPdf(aperta.id, t, dati, segnale);
        if (!t.ha_miniatura) await salvaMiniatura(t, disegni);
        fatte++;
        riuscite++;
        di("tavola", { tavola: x, numero });
      } catch (e) {
        annullato(segnale);
        // senza sessione o senza permesso falliscono tutte: inutile insistere
        if (e instanceof ErroreApi && (e.stato === 401 || e.stato === 403)) throw e;
        const errore = e instanceof Error ? e.message : String(e);
        fatte++;
        await conPazienza(() => json(`/tavole/stampe/${id(aperta.id)}/tavole/${id(x)}/errore`, "POST", { messaggio: errore.slice(0, 1900) }, segnale), segnale);
        di("tavola", { tavola: x, numero: t?.numero, errore });
      }
    }
    if (daSola && riuscite) await unisciEScarica(aperta.id, riuscite < voglio.length, segnale);
    di("finita");
  } catch (e) {
    if (segnale.aborted) di("annullata");
    else di("errore", { errore: e instanceof Error ? e.message : String(e) });
  } finally {
    await s.libera().catch(() => undefined);
  }
}

async function unisciEScarica(stampa: string, incompleta: boolean, segnale: AbortSignal): Promise<void> {
  let s = await json<StampaApi>(`/tavole/stampe/${id(stampa)}/componi`, "POST", { incompleta }, segnale);
  while (s.stato === "in_corso") {
    await attendi(1000, segnale);
    annullato(segnale);
    s = await json<StampaApi>(`/tavole/stampe/${id(stampa)}`, "GET", undefined, segnale);
  }
  if (s.stato !== "pronta") throw new Error(s.errore ?? "I PDF non si sono uniti.");
  (s.file ?? []).forEach((f, i) => {
    const a = document.createElement("a");
    a.href = `/api/v1/bim/tavole/stampe/${id(stampa)}/file/${i}`;
    a.download = f.nome;
    document.body.append(a);
    a.click();
    a.remove();
  });
}
