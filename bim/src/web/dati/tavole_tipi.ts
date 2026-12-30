import type { Cartiglio, Foglio } from "./foglio";

/** Risposte dell'API delle tavole usate dallo spazio carta. */
export interface SerieTavole { id: string; titolo: string; codice?: string | null; sede_id?: number | string | null; cartiglio_id?: string | null; stato?: string | null }
export interface TavolaBreve {
  id: string; numero: string; titolo: string; serie_id?: string; formato?: string; aggiornato_il?: string; miniatura?: string | null;
}
export interface Tavola extends TavolaBreve {
  /** approvazione della serie: un cambio del foglio la riporta «in lavorazione» */
  stato?: string;
  stato_nome?: string;
  foglio: Foglio;
  aggiornato_il: string;
  /** ciò che il disegno prende da fuori del foglio: cartiglio, valori dei campi, revisioni, lenti */
  contorno?: { cartiglio?: Cartiglio | null; valori?: Record<string, string>; revisioni?: unknown[]; lenti?: unknown } | null;
}
export interface SegnalazioneCarta {
  id: string; numero: number; titolo: string; stato: string; descrizione?: string | null; tavola?: { tavola_id: string; x: number; y: number } | null;
}
export interface LenteBreve {
  id: string; titolo: string; dati?: { regole?: { nome: string; colore: string; opacita?: number; spenta?: boolean }[] };
}
