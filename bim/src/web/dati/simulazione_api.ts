/** Chiamate a /api/v1/bim/simulazione (api/src/routers/bim_simulazione.py). */
import { chiama } from "../api";
import type { Filtro } from "../tipi";
import type { Simulazione, TipoAttivita } from "./simulazione";

export interface ContrattoSimulabile { id: number; codice: string | null; titolo: string | null; del_modello: boolean; cronoprogramma: boolean; simulazione: boolean }
export interface CambioElementi { versione: string; aggiungi?: string[]; togli?: string[]; togli_persi?: boolean; filtri?: Filtro[]; modo?: "tutti" | "uno" }
export interface CambioAttivita { attivita_id: string; tipo?: TipoAttivita; elementi?: CambioElementi[] }
export interface RigaProposta {
  gruppo: string;
  attivita_id: string | null;
  motivo: string;
  modelli: { versione: string; guid: string[] }[];
  elementi: number;
  non_trovati: number;
  detrazioni: number;
}
const BASE = "/simulazione";
const elenco = (v: string[]) => v.map(encodeURIComponent).join(",");
const json = async <T>(p: string, metodo = "GET", dati?: unknown): Promise<T> => (await chiama(BASE + p, dati === undefined ? { method: metodo }
  : { method: metodo, headers: { "Content-Type": "application/json" }, body: JSON.stringify(dati) })).json() as Promise<T>;

export const apiSimulazione = {
  contratti: (versioni: string[]) => json<{ contratti: ContrattoSimulabile[]; totale: number }>(`/contratti?versioni=${elenco(versioni)}`),
  leggi: (c: number, versioni: string[]) => json<Simulazione>(`/${c}?versioni=${elenco(versioni)}`),
  collega: (c: number, versione: number, versioni: string[], voci: CambioAttivita[]) => json<Simulazione>(`/${c}/collega`, "POST", { versione, versioni, voci }),
  riallinea: (c: number, versione: number, versioni: string[]) => json<Simulazione>(`/${c}/riallinea`, "POST", { versione, versioni }),
  sposta: (c: number, id: string, versione: number, versioni: string[], attivita_id: string) =>
    json<Simulazione>(`/${c}/collegamenti/${encodeURIComponent(id)}/sposta`, "POST", { versione, versioni, attivita_id }),
  togli: (c: number, id: string, versione: number, versioni: string[]) =>
    json<Simulazione>(`/${c}/collegamenti/${encodeURIComponent(id)}?versione=${versione}&versioni=${elenco(versioni)}`, "DELETE"),
  computi: (c: number, versioni: string[]) => json<{ computi: { id: string; titolo: string; misure: number }[]; altri: number }>(`/${c}/computi?versioni=${elenco(versioni)}`),
  proposta: (c: number, versioni: string[], bozza_id: string, per: "categorie" | "capitoli") =>
    json<{ computo: string; righe: RigaProposta[] }>(`/${c}/proposta`, "POST", { versioni, bozza_id, per }),
  async tabella(c: number, versioni: string[], giorno: string, elementi: boolean, formato: string): Promise<{ nome: string; dati: Blob }> {
    const r = await chiama(`${BASE}/${c}/tabella?versioni=${elenco(versioni)}&giorno=${giorno}&elenco=${elementi ? "elementi" : "attivita"}&formato=${formato}`);
    const nome = /filename="?([^";]+)"?/i.exec(r.headers.get("Content-Disposition") ?? "")?.[1];
    return { nome: nome ?? `simulazione.${formato}`, dati: await r.blob() };
  },
};
