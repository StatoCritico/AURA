import type {
  ConfigMappa, ContestoSede, Indice, RicercaSalvata, RichiestaEsplora, RispostaEsplora, Verifica, VistaSalvata,
} from "./tipi";

const BASE = "/api/v1/bim";
const MAPPA = "/api/v1/patrimonio/mappa";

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

async function chiama(percorso: string, o: RequestInit = {}, base = BASE): Promise<Response> {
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

  verifiche: async (sede?: string | number | null) =>
    elenco<Verifica>(await json(`/verifiche${sede == null ? "" : `?sede_id=${id(String(sede))}`}`)),
  verifica: (v: string) => json<Verifica>(`/verifiche/${id(v)}`),
  salvaVerifica: (v: Record<string, unknown>) => json<Verifica>("/verifiche", invia("POST", v)),
};
