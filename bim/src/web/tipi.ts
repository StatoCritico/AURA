/** Tipi del contratto (progettazione/aura_bim.md) usati dal visualizzatore. */
import type { MessaggioGenera, RichiestaGenera } from "./dati/genera";
import type { MessaggioStampa, OpzioniStampa } from "./dati/stampa";

export type Disciplina =
  | "architettonico" | "strutturale" | "impianti" | "meccanico" | "elettrico"
  | "antincendio" | "idrico" | "coordinato" | "altro";

export interface VersioneAperta {
  id: string;
  titolo: string;
  disciplina?: Disciplina | string | null;
}

export type Modo = "visualizzatore" | "esplora" | "verifica" | "tavole" | "carta";
export type Permesso = "usa" | "mostra";
export type Tema = "chiaro" | "scuro";

/** Riquadro minx, miny, minz, maxx, maxy, maxz in metri, Z in alto come nell'IFC. */
export type Riquadro = [number, number, number, number, number, number];

export interface ElementoIndice {
  id: number;
  guid: string;
  classe: string;
  tipo?: string | null;
  nome?: string | null;
  codice?: string | null;
  piano?: number | string | null;
  materiali?: string[];
  pset?: Record<string, Record<string, unknown>>;
  quantita?: Record<string, unknown>;
  box?: Riquadro | null;
  tipo_predefinito?: string | null;
  nome_lungo?: string | null;
  descrizione?: string | null;
  classificazioni?: { sistema?: string | null; codice?: string | null; nome?: string | null }[];
  geometria?: { area?: number | null; volume?: number | null; triangoli?: number } | null;
}

export interface PianoIndice {
  id: number;
  guid: string;
  nome: string;
  quota: number | null;
}

export interface NodoSpaziale {
  id?: number | null;
  guid?: string | null;
  classe?: string | null;
  nome?: string | null;
  figli?: NodoSpaziale[];
  children?: NodoSpaziale[];
  /** elementi contenuti dati come soli id */
  elementi?: number[];
}

export interface Indice {
  schema?: string;
  progetto?: Record<string, unknown>;
  unita?: Record<string, unknown>;
  piani?: PianoIndice[];
  elementi: ElementoIndice[];
  spaziale?: NodoSpaziale | NodoSpaziale[] | null;
}

export type Operatore = "=" | "!=" | "contiene" | ">" | ">=" | "<" | "<=" | "esiste" | "manca";
export interface Filtro {
  campo: string;
  op: Operatore;
  valore?: string | number | boolean;
}

/** Una regola di una lente: gli elementi che rispondono ai filtri prendono il colore. */
export interface RegolaLente {
  nome: string;
  filtri: Filtro[];
  modo: "tutti" | "uno";
  colore: string;
  /** 0 = non si vedono, 1 = pieni */
  opacita: number;
  /** regola spenta: è come se non ci fosse */
  spenta?: boolean;
}
/** Contenuto di `bim_lenti.dati`: vince la prima regola che vale. */
export interface DatiLente {
  formato: 1;
  regole: RegolaLente[];
  /** chi non risponde a nessuna regola: colore null = il suo */
  altri: { colore: string | null; opacita: number };
}
export interface LenteSalvata {
  id: string;
  titolo: string;
  descrizione?: string | null;
  dati: DatiLente;
  condivisa: boolean;
  /** null = vale per tutto l'ente */
  sede_id: number | null;
  mia: boolean;
  creato_da?: string | null;
  aggiornato_il?: string | null;
}

export interface RichiestaEsplora {
  versioni: string[];
  filtri: Filtro[];
  modo: "tutti" | "uno";
  raggruppa?: string;
  pagina?: number;
  per_pagina?: number;
  /** tutti gli elementi trovati come {versione, guid}, oltre alla pagina */
  con_guid?: boolean;
}

export interface RispostaEsplora {
  totale: number;
  righe: Record<string, unknown>[];
  gruppi?: { valore: string | null; conteggio: number; quantita?: Record<string, number> }[] | null;
  elementi?: RiferimentoElemento[];
  colonne?: (string | { chiave: string; titolo?: string })[] | null;
}

export interface RiferimentoElemento {
  versione: string;
  guid: string;
}
export interface ElementoScelto extends RiferimentoElemento {
  id: number;
  classe: string;
  nome: string;
}

/** Stato di una sezione in coordinate dell'IFC (metri, Z in alto): vale anche dopo un ricaricamento. */
export interface DatiSezione {
  nome: string;
  normale: [number, number, number];
  punto: [number, number, number];
  attiva: boolean;
}

export interface DatiCamera {
  proiezione: "prospettica" | "ortografica";
  posizione: [number, number, number];
  bersaglio: [number, number, number];
  zoom: number;
}

/** Contenuto di `bim_viste.dati`. */
export interface DatiVista {
  formato: 1;
  versioni: string[];
  camera: DatiCamera;
  modelli_spenti: string[];
  classi_spente: Record<string, string[]>;
  nascosti: Record<string, string[]>;
  isolati: Record<string, string[]> | null;
  fantasma: boolean;
  selezione: RiferimentoElemento[];
  sezioni: DatiSezione[];
  colora: string | null;
  /** id della lente accesa: di bim_lenti, oppure «pronta:…»; manca nelle viste salvate prima delle lenti */
  lente?: string | null;
  /** copia della lente: serve se non è salvata, o se poi viene tolta o non è condivisa con chi apre la vista */
  lente_dati?: { titolo: string; dati: DatiLente } | null;
  /** rilievi accesi (nuvole di punti) */
  nuvole?: string[];
  /** piante DXF accese */
  piante?: string[];
  /** dintorni della sede; manca nelle viste salvate prima del 26/12/2026 */
  contesto?: DatiContesto;
}

export type SfondoContesto = "ortofoto" | "mappa" | "nessuno";
export interface DatiContesto {
  acceso: boolean;
  sfondo: SfondoContesto;
  finestre: boolean;
  sovrapposti: boolean;
}
/** GET /bim/contesto: `x`, `y` = punto del modello che sta a `lat`, `lon`; con origine «sede» le coordinate mancano. */
export interface ContestoSede {
  sede: { id: number; nome: string; lat: number; lon: number } | null;
  posizione: {
    origine: "salvata" | "crs" | "coordinate" | "sito" | "sede";
    rotazione: number; x?: number; y?: number; lat?: number; lon?: number; quota?: number;
  } | null;
  salvabile: boolean;
  avviso: string | null;
}
/** GET /patrimonio/mappa/config, la parte che serve qui. */
export interface FonteMappa {
  id: string;
  nome: string;
  attribuzione: string;
  zoom_max?: number;
  anni?: number[];
  diretta?: { url: string };
}
export interface ConfigMappa {
  fonti: FonteMappa[];
  edifici3d: string;
}

export interface VistaSalvata {
  id: string;
  titolo: string;
  dati: DatiVista;
  condivisa?: boolean;
  creato_da?: string | number | null;
}

export interface RicercaSalvata {
  id: string;
  titolo: string;
  dati: { filtri: Filtro[]; modo: "tutti" | "uno"; raggruppa?: string };
  condivisa?: boolean;
}

export interface EsitoIds {
  chiave: string;
  specifica: string;
  versione: string;
  id: number;
  guid: string;
  classe: string;
  nome: string;
  superato: boolean;
  motivi: string[];
  /** i motivi in una riga: lo usano le segnalazioni */
  motivo: string;
}

export interface RiepilogoSpecifica {
  nome: string;
  descrizione?: string;
  requisiti?: string;
  esito: "superata" | "non_superata" | "non_applicabile" | "non_eseguita";
  applicabili: number;
  superati: number;
  falliti: number;
  nota?: string;
}

export interface RiepilogoIds {
  file: string;
  titolo: string;
  versioni: string[];
  specifiche: RiepilogoSpecifica[];
  superate: number;
  non_superate: number;
  non_eseguite?: number;
  elementi_falliti: number;
}

/** Una voce dell'archivio degli IDS (`GET /ids`); id «ontologia»: ricavato dall'ontologia dell'ente. */
export interface IdsArchiviato {
  id: string;
  titolo: string;
  numero?: number | null;
  specifiche?: number;
  nota?: string | null;
}

export interface EsitoClash {
  chiave: string;
  a: { modello: string | number; id: number; guid: string; classe?: string; nome?: string; versione?: string };
  b: { modello: string | number; id: number; guid: string; classe?: string; nome?: string; versione?: string };
  tipo: string;
  distanza_mm?: number | null;
  punto?: [number, number, number];
  stato?: string;
  /** Dal controllo precedente: fra elementi rimasti uguali, non riprovata. */
  riportata?: boolean;
}
/** Interferenze da guardare insieme (GET /verifiche/<id>/gruppi). */
export interface GruppoEsiti {
  id: string;
  titolo: string;
  conteggio: number;
  chiavi: string[];
  peggiore_mm: number | null;
  elemento?: { guid?: string; versione?: string };
}

export interface Verifica {
  id: string;
  tipo: "clash" | "ids" | "confronto" | "dati";
  titolo: string;
  stato?: string;
  errore?: string | null;
  versioni?: string[];
  parametri?: Record<string, unknown>;
  riepilogo?: Record<string, unknown>;
  esiti?: unknown;
  creato_il?: string;
}

export interface ViewpointBcf {
  guid: string;
  /** 2 = coordinate della BCF-API (Z in alto) */
  format_version?: number;
  perspective_camera?: CameraBcf & { field_of_view: number };
  orthogonal_camera?: CameraBcf & { view_to_world_scale: number };
  components?: {
    selection?: { ifc_guid: string | null }[];
    visibility?: {
      default_visibility?: boolean;
      exceptions?: { ifc_guid: string | null }[];
      view_setup_hints?: Record<string, boolean>;
    };
    coloring?: { color: string; components: { ifc_guid: string | null }[] }[];
  };
  clipping_planes?: { location: Xyz; direction: Xyz }[];
  /** solo in AURA (il BCF porta i colori, non i nomi): la lente con cui è stata fatta la vista; le voci sono nell'ordine di `coloring` */
  lente?: { id: string | null; titolo: string; voci: { nome: string; colore: string }[]; altri: { colore: string | null; opacita: number } | null };
}
export interface Xyz { x: number; y: number; z: number }
export interface CameraBcf {
  camera_view_point: Xyz;
  camera_direction: Xyz;
  camera_up_vector: Xyz;
  aspect_ratio?: number;
}

export type MessaggioIn =
  | {
      tipo: "apri";
      versioni: VersioneAperta[];
      modo?: Modo;
      permesso?: Permesso;
      tema?: Tema;
      /** facoltativi, in aggiunta al contratto */
      sede_id?: number | string | null;
      sede_nome?: string;
      verifica?: string;
      /** con modo «carta»: la tavola da aprire; senza `versioni` restano i modelli già aperti */
      tavola?: string;
      /** rilievi da accendere; con questi si può aprire anche senza modelli */
      nuvole?: string[];
    }
  | { tipo: "evidenzia"; elementi: RiferimentoElemento[]; gruppi?: RiferimentoElemento[][]; zoom?: boolean }
  | { tipo: "vista"; dati: DatiVista | ViewpointBcf; fuoco?: boolean }
  /** tavole da stampare in PDF, generazione di una serie; «annulla» ferma quella in corso */
  | { tipo: "stampa"; tavole: string[]; opzioni?: OpzioniStampa }
  | { tipo: "genera"; richiesta: RichiestaGenera }
  | { tipo: "annulla" }
  /** piante DXF da accendere (pannelli/piante_dxf.ts); le altre si spengono */
  | { tipo: "piante"; piante: string[] }
  | { tipo: "stato?" }
  | { tipo: "viewpoint?" };

export type MessaggioOut =
  | { tipo: "pronto" }
  | MessaggioStampa
  | MessaggioGenera
  | { tipo: "caricato"; versioni: string[] }
  | { tipo: "selezione"; elementi: ElementoScelto[] }
  | { tipo: "stato"; dati: DatiVista }
  | { tipo: "viewpoint"; bcf: ViewpointBcf; immagine: string }
  /** da «Esplora»: gli elementi trovati si vogliono correggere in Excel; la finestra la apre l'app */
  | { tipo: "correggi"; ricerca: { versioni: string[]; filtri: RichiestaEsplora["filtri"]; modo?: RichiestaEsplora["modo"]; totale: number } }
  | { tipo: "verifica_avviata"; verifiche: string[] }
  /** una tavola dello spazio carta è stata cambiata (salvata: false) o salvata */
  | { tipo: "tavola"; id: string; salvata: boolean }
  | { tipo: "ids"; riepilogo: RiepilogoIds; esiti: EsitoIds[] }
  /** interferenze avviate dal pannello «Verifica» */
  | { tipo: "verifica"; id: string }
  | { tipo: "errore"; messaggio: string };
