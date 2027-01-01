import type { IndiceNuvola } from "./adattatore/nuvole";
import type { AspettoPianta } from "./adattatore/piante_dxf";
import type { Allineamento, Coppia, Terna } from "./dati/allinea";
import type { PosizionePianta, Punto } from "./dati/pianta_dxf";
import type {
  ConfigMappa, ContestoSede, GruppoEsiti, IdsArchiviato, Indice, LenteSalvata, RicercaSalvata, RichiestaEsplora, RispostaEsplora, Verifica, VistaSalvata,
} from "./tipi";
import type { LenteBreve, SegnalazioneCarta, SerieTavole, Tavola, TavolaBreve } from "./dati/tavole_tipi";

/** Riga di `GET /nuvole` (api/src/routers/bim_nuvole.py). */
export interface Rilievo {
  id: string;
  titolo: string;
  data_rilievo: string | null;
  eseguito_da: string | null;
  punti: number | null;
  stato: string;
  errore: string | null;
  avanzamento: number;
  /** null: mai preparato, non si può accendere */
  impronta: string | null;
  allineamento: Allineamento | null;
  statistiche: { passo_mm?: number } | null;
}

/** Riga di `GET /piante` (api/src/routers/bim_piante.py). */
export interface PiantaDxf {
  id: string;
  titolo: string;
  piano: string | null;
  quota: number;
  nome_file: string;
  stato: string;
  errore: string | null;
  /** null: mai letta, non si può accendere */
  impronta: string | null;
  unita_file: string | null;
  unita: string | null;
  metri_per_unita: number | null;
  misura_m: [number, number] | null;
  avviso_scala: string | null;
  layer: { nome: string; colore: string; linee: number; testi: number }[] | null;
  aspetto: Partial<AspettoPianta> | null;
  posizione: PosizionePianta | null;
  statistiche: { avvisi?: string[] } | null;
  revisione: number;
}

const BASE = "/api/v1/bim";
const MAPPA = "/api/v1/patrimonio/mappa";

/** Storia di un elemento fra le versioni del suo modello (api/src/routers/bim_flussi.py). */
export interface RigaStoria {
  versione: { id: string; numero: number; creato_il: string; creato_da: string | null; nota: string | null };
  esito: "presente" | "aggiunto" | "modificato" | "invariato" | "tolto" | "assente" | "non_letta";
  da_versione: number | null;
  campi: { campo: string; prima: unknown; dopo: unknown }[];
  motivo?: string;
}
export interface StoriaElemento {
  guid: string;
  modello: { id: string; titolo: string };
  righe: RigaStoria[];
  /** ci sono versioni più vecchie di questa, da chiedere */
  altre_prima_di: number | null;
}

export class ErroreApi extends Error {
  constructor(messaggio: string, readonly stato: number) {
    super(messaggio);
  }
}
const MESSAGGI: Record<number, string> = {
  401: "La sessione è scaduta: accedi di nuovo ad AURA.",
  403: "Non hai il permesso per questa operazione.",
  404: "Non trovato: il modello o l'elemento richiesto non c'è più.",
  409: "Il modello non è ancora pronto: la conversione è in corso.",
  413: "I dati sono troppo grandi per essere salvati.",
  429: "Troppe richieste: riprova fra poco.",
  502: "Il servizio BIM non risponde.",
  503: "Il servizio BIM non è disponibile.",
};

export async function chiama(percorso: string, o: RequestInit = {}, base = BASE): Promise<Response> {
  let r: Response;
  try {
    r = await fetch(base + percorso, { credentials: "same-origin", ...o });
  } catch (e) {
    if (o.signal?.aborted) throw e;
    throw new ErroreApi("AURA non risponde: controlla la connessione.", 0);
  }
  if (r.ok) return r;
  let dettaglio = "";
  try {
    const j = (await r.json()) as { detail?: unknown; errore?: unknown };
    const d = j.detail ?? j.errore;
    if (typeof d === "string") dettaglio = d;
  } catch {
    /* corpo non JSON */
  }
  throw new ErroreApi(dettaglio || MESSAGGI[r.status] || `Errore del server (${r.status}).`, r.status);
}
const json = async <T>(p: string, o?: RequestInit, base?: string): Promise<T> => (await chiama(p, o, base)).json() as Promise<T>;
const invia = (metodo: string, dati: unknown): RequestInit => ({
  method: metodo, headers: { "Content-Type": "application/json" }, body: JSON.stringify(dati),
});
/** Gli elenchi possono arrivare come lista o come {righe:[…]}. */
const elenco = <T>(j: unknown): T[] => {
  if (Array.isArray(j)) return j as T[];
  const o = (j ?? {}) as Record<string, unknown>;
  for (const k of ["righe", "elementi", "items", "risultati"]) if (Array.isArray(o[k])) return o[k] as T[];
  return [];
};
const id = encodeURIComponent;

export const api = {
  async frag(versione: string, avanzamento: (letti: number, totale: number) => void, stop: AbortSignal): Promise<ArrayBuffer> {
    const r = await chiama(`/versioni/${id(versione)}/frag`, { signal: stop });
    // con una compressione di trasporto Content-Length non è la misura di ciò che si legge
    const totale = r.headers.get("Content-Encoding") ? 0 : Number(r.headers.get("Content-Length")) || 0;
    if (!r.body) return r.arrayBuffer();
    const lettore = r.body.getReader();
    const pezzi: Uint8Array[] = [];
    let letti = 0;
    for (;;) {
      const { done, value } = await lettore.read();
      if (done) break;
      pezzi.push(value);
      letti += value.byteLength;
      avanzamento(letti, totale);
    }
    const tutto = new Uint8Array(letti);
    let p = 0;
    for (const x of pezzi) {
      tutto.set(x, p);
      p += x.byteLength;
    }
    return tutto.buffer;
  },
  indice: (versione: string, stop: AbortSignal) =>
    json<Indice>(`/versioni/${id(versione)}/indice`, { signal: stop }),
  storia: (guid: string, versione: string, primaDi?: number) =>
    json<StoriaElemento>(`/elementi/${id(guid)}/storia?versione=${id(versione)}${primaDi == null ? "" : `&prima_di=${primaDi}`}`),

  viste: async (sede?: string | number | null) =>
    elenco<VistaSalvata>(await json(`/viste${sede == null ? "" : `?sede_id=${id(String(sede))}`}`)),
  salvaVista: (v: { titolo: string; dati: unknown; condivisa: boolean; sede_id?: string | number | null }) =>
    json<VistaSalvata>("/viste", invia("POST", v)),
  togliVista: (v: string) => chiama(`/viste/${id(v)}`, { method: "DELETE" }),

  ricerche: async () => elenco<RicercaSalvata>(await json("/ricerche")),
  salvaRicerca: (v: { titolo: string; dati: unknown; condivisa: boolean }) =>
    json<RicercaSalvata>("/ricerche", invia("POST", v)),
  togliRicerca: (v: string) => chiama(`/ricerche/${id(v)}`, { method: "DELETE" }),

  esplora: (r: RichiestaEsplora) => json<RispostaEsplora>("/esplora", invia("POST", r)),
  esporta: async (r: RichiestaEsplora, formato: "csv" | "xlsx" | "json"): Promise<{ nome: string; dati: Blob }> => {
    const x = await chiama(`/esplora/esporta?formato=${formato}`, invia("POST", r));
    const nome = /filename="?([^";]+)"?/i.exec(x.headers.get("Content-Disposition") ?? "")?.[1];
    return { nome: nome ?? `ricerca_bim.${formato}`, dati: await x.blob() };
  },

  contesto: (versioni: string[], x: number, y: number) =>
    json<ContestoSede>(`/contesto?versioni=${versioni.map(id).join(",")}&centro=${x},${y}`),
  salvaPosizione: (p: { versioni: string[]; x: number; y: number; lat: number; lon: number; rotazione: number; quota: number }) =>
    chiama("/posizione", invia("PUT", p)),
  togliPosizione: (versioni: string[]) => chiama(`/posizione?versioni=${versioni.map(id).join(",")}`, { method: "DELETE" }),
  // fonti, archivi degli edifici e tetti scelti: le stesse rotte della mappa di Patrimonio
  configMappa: () => json<ConfigMappa>("/config", undefined, MAPPA),
  tetti: async () => (await json<{ tetti?: Record<string, unknown> }>("/tetti", undefined, MAPPA)).tetti ?? {},

  /** le lenti proprie e condivise: dell'ente e, se indicata, della sede */
  lenti: async (sede?: string | number | null) =>
    elenco<LenteSalvata>(await json(`/lenti${sede == null ? "" : `?sede_id=${id(String(sede))}`}`)),
  lente: (v: string) => json<LenteSalvata>(`/lenti/${id(v)}`),
  salvaLente: (v: Record<string, unknown>) => json<LenteSalvata>("/lenti", invia("POST", v)),
  cambiaLente: (v: string, dati: Record<string, unknown>) => json<LenteSalvata>(`/lenti/${id(v)}`, invia("PATCH", dati)),
  togliLente: (v: string) => chiama(`/lenti/${id(v)}`, { method: "DELETE" }),

  verifiche: async (sede?: string | number | null, tipo?: Verifica["tipo"]) => {
    const q = [sede == null ? "" : `sede_id=${id(String(sede))}`, tipo ? `tipo=${tipo}` : ""].filter(Boolean).join("&");
    return elenco<Verifica>(await json(`/verifiche${q ? `?${q}` : ""}`));
  },
  verifica: (v: string) => json<Verifica>(`/verifiche/${id(v)}`),
  gruppiEsiti: async (v: string, criterio: string, distanza: string) =>
    (await json<{ gruppi: GruppoEsiti[] }>(`/verifiche/${id(v)}/gruppi?criterio=${id(criterio)}&distanza_m=${id(distanza)}`)).gruppi,
  /** Archivio degli IDS dell'ente; il primo può essere quello ricavato dall'ontologia. */
  idsArchivio: async () => elenco<IdsArchiviato>(await json("/ids")),
  idsXml: async (v: string) => (await chiama(`/ids/${id(v)}/xml`)).text(),
  idsSulServer: (v: string, versioni: string[], sede?: string | number | null) =>
    json<{ verifiche: string[] }>("/ids/esegui", invia("POST", { ids: [v], versioni, sede_id: sede ?? null })),
  salvaVerifica: (v: Record<string, unknown>) => json<Verifica>("/verifiche", invia("POST", v)),

  nuvole: async (sede?: string | number | null) =>
    elenco<Rilievo>(await json(`/nuvole${sede == null ? "" : `?sede_id=${id(String(sede))}`}`)),
  indiceNuvola: (n: string, impronta: string) => json<IndiceNuvola>(`/nuvole/${id(n)}/indice/${id(impronta)}`),
  bloccoNuvola: async (n: string, impronta: string, da: number, a: number, stop: AbortSignal) =>
    (await chiama(`/nuvole/${id(n)}/blocchi/${id(impronta)}/${da}-${a}`, { signal: stop })).arrayBuffer(),
  allineaNuvola: (n: string, v: { modo: string; coppie?: Coppia[]; rotazione?: number; perno?: Terna; traslazione?: Terna }) =>
    json<Rilievo>(`/nuvole/${id(n)}/allineamento`, invia("PUT", v)),

  piante: async (sede?: string | number | null) =>
    elenco<PiantaDxf>(await json(`/piante${sede == null ? "" : `?sede_id=${id(String(sede))}`}`)),
  disegnoPianta: async (n: string, impronta: string) => (await chiama(`/piante/${id(n)}/disegno/${id(impronta)}`)).arrayBuffer(),
  salvaPianta: (n: string, v: { revisione: number; aspetto: AspettoPianta; quota: number; piano: string | null; unita: string }) =>
    json<PiantaDxf>(`/piante/${id(n)}`, invia("PATCH", v)),
  posizionePianta: (n: string, v: { revisione: number; modo: string; disegno?: Punto[]; modello?: Punto[]; tieni_scala?: boolean }) =>
    json<PiantaDxf>(`/piante/${id(n)}/posizione`, invia("PUT", v)),
};

/** Spazio carta: tavole e serie (progettazione/aura_bim_2.md), lenti e segnalazioni che gli servono. */
export const apiCarta = {
  serie: async (sede?: string | number | null) =>
    elenco<SerieTavole>(await json(`/tavole/serie${sede == null ? "" : `?sede_id=${id(String(sede))}`}`)),
  creaSerie: (v: { titolo: string; sede_id: string | number | null }) => json<SerieTavole>("/tavole/serie", invia("POST", v)),
  tavole: async (serie: string) => elenco<TavolaBreve>(await json(`/tavole/serie/${id(serie)}/tavole`)),
  tavola: (v: string) => json<Tavola>(`/tavole/${id(v)}`),
  creaTavola: (serie: string, v: { titolo: string; numero?: string; foglio?: unknown }) =>
    json<Tavola>(`/tavole/serie/${id(serie)}/tavole`, invia("POST", v)),
  /** `aggiornato_il` è quello letto: se nel frattempo un altro ha salvato risponde 409 */
  salvaTavola: (v: string, dati: Record<string, unknown>) => json<Tavola>(`/tavole/${id(v)}`, invia("PATCH", dati)),
  duplicaTavola: (v: string) => json<Tavola>(`/tavole/${id(v)}/duplica`, invia("POST", {})),
  cartigli: async () => elenco<{ id: string; nome: string; dati?: unknown }>(await json("/tavole/cartigli")),
  lenti: async (sede?: string | number | null) =>
    elenco<LenteBreve>(await json(`/lenti${sede == null ? "" : `?sede_id=${id(String(sede))}`}`)),
  lente: (v: string) => json<unknown>(`/lenti/${id(v)}`),
  segnalazioni: async (tavola: string) => elenco<SegnalazioneCarta>(await json(`/segnalazioni?tavola_id=${id(tavola)}`)),
  creaSegnalazione: (v: Record<string, unknown>) => json<SegnalazioneCarta>("/segnalazioni", invia("POST", v)),
};
