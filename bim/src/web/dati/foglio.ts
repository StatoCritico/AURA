/** Spazio carta: contratto fra l'editor (pannelli/carta.ts), il disegno (dati/foglio_disegno.ts), il PDF e l'API
 *  (`bim_tavole.foglio`). Tutte le misure sul foglio sono in millimetri, origine in alto a sinistra, y verso il basso;
 *  quelle «nel modello» sono in metri nelle coordinate dell'IFC, Z in alto. Vedi progettazione/aura_bim_2.md. */
import type { DatiSezione, Riquadro } from "../tipi";

export const FORMATO_FOGLIO = 1;

export type Vec2 = [number, number];
export type Vec3 = [number, number, number];

export interface Carta {
  /** A4…A0, «lungo» o «libero» */
  nome: string;
  larga: number;
  alta: number;
  margini: { sinistra: number; destra: number; alto: number; basso: number };
}

/** `taglio` = altezza del taglio sopra `quota`; `profondita` = metri che si vedono dietro il taglio (sotto, per la pianta).
 *  Sezione: si guarda da `da` verso `a` tenendo `da` a sinistra; per il verso opposto si scambiano i due punti.
 *  Che cosa inquadra una finestra. `piano` è il nome con la quota: si ritrova anche in una versione nuova del modello. */
export type Soggetto =
  | { tipo: "pianta"; piano: string; quota: number; taglio: number; profondita: number }
  | { tipo: "prospetto"; lato: "fronte" | "retro" | "sinistra" | "destra" }
  | { tipo: "sezione"; nome: string; da: Vec3; a: Vec3; profondita: number; altezza: [number, number] | null }
  | { tipo: "assonometria"; direzione: Vec3; sezioni: DatiSezione[] }
  /** solo testo e segni, senza modello */
  | { tipo: "vuota" };

export interface Finestra {
  id: string;
  soggetto: Soggetto;
  /** versioni dei modelli inquadrati (id di bim_versioni) */
  versioni: string[];
  /** riquadro sul foglio */
  x: number; y: number; larga: number; alta: number;
  /** 1:scala */
  scala: number;
  /** gradi, antiorari */
  ruota: number;
  /** punto del disegno (metri del disegno) al centro del riquadro; null = centrato da solo */
  centro: Vec2 | null;
  titolo: string;
  mostra_titolo: boolean;
  cornice: boolean;
  /** scala, centro e contenuto non si cambiano per sbaglio */
  bloccata: boolean;
  nascoste: boolean;
  /** classi IFC spente in questa finestra */
  classi_spente: string[];
  /** classi che partono spente (locali, aperture) accese in questa finestra */
  classi_accese?: string[];
  /** lente (bim_lenti) che dà i colori; null = penne del foglio */
  lente: string | null;
  quote: QuotaFoglio[];
}

export interface QuotaFoglio { id: string; a: Vec2; b: Vec2; distanza: number; testo?: string | null }

/** Penne: spessori in mm e colore, come una tabella di stampa del CAD. */
export interface Penna { spessore: number; colore: string; tratteggio?: number[] }
export interface Penne { sezione: Penna; proiezione: Penna; nascoste: Penna; quote: Penna; testi: Penna; segni: Penna; squadratura: Penna }

export type Annotazione =
  | { id: string; tipo: "testo"; x: number; y: number; testo: string; alto: number; grassetto?: boolean; ruota?: number; larga?: number }
  | { id: string; tipo: "linea" | "freccia"; punti: Vec2[] }
  | { id: string; tipo: "rettangolo" | "nuvola"; x: number; y: number; larga: number; alta: number; revisione?: string }
  | { id: string; tipo: "nord"; x: number; y: number; angolo: number; alto: number }
  | { id: string; tipo: "scala_grafica"; x: number; y: number; finestra: string }
  | { id: string; tipo: "legenda"; x: number; y: number; larga: number; lente: string }
  | { id: string; tipo: "immagine"; x: number; y: number; larga: number; alta: number; dati: string }
  /** segnalazione BCF appuntata sul foglio */
  | { id: string; tipo: "segnalazione"; x: number; y: number; segnalazione: string; numero: number };

export interface Foglio {
  formato: typeof FORMATO_FOGLIO;
  carta: Carta;
  /** id di bim_cartigli; null = cartiglio semplice di AURA */
  cartiglio: string | null;
  /** valori dei campi del cartiglio scritti a mano; gli altri si compilano da soli */
  campi: Record<string, string>;
  finestre: Finestra[];
  annotazioni: Annotazione[];
  penne: Penne;
  /** come si stampa: anche i colori delle lenti e delle immagini diventano neri o grigi; manca = «colori» */
  colori?: "bn" | "grigi" | "colori";
}

/** Disegno di una finestra già calcolato: metri del disegno, x a destra, y in basso. */
export interface DisegnoFinestra {
  sezione: Float32Array;
  proiezione: Float32Array;
  nascoste: Float32Array;
  /** segmenti colorati dalla lente: colore → segmenti */
  colorati?: Map<string, Float32Array>;
  /** fra i colorati, i soli segmenti tagliati: si ripassano con lo spessore della penna `sezione` */
  colorati_sezione?: Map<string, Float32Array>;
  /** punto dell'IFC (metri) da cui si misura il disegno: serve per tornare al modello */
  origine?: Vec3;
  riquadro: [number, number, number, number];
}
export type Disegni = Map<string, DisegnoFinestra>;

/** Cartiglio: linee, testi fissi e campi, in mm dall'angolo in basso a destra dell'area utile: x cresce verso sinistra, y verso l'alto.
 *  Di campi, logo e tabella x e y sono l'angolo in basso a sinistra (dei campi, l'inizio della riga di base). */
export interface Cartiglio {
  id: string;
  nome: string;
  larga: number;
  alta: number;
  linee: { da: Vec2; a: Vec2; spessore: number }[];
  testi: { x: number; y: number; testo: string; alto: number; grassetto?: boolean }[];
  /** chiave: titolo, numero, serie, scala, formato, data, revisione, stato, sede, contratto, cup, cig, progettista, disegnatore, verificatore, approvato_da, foglio_di … o libera */
  campi: { chiave: string; etichetta: string; x: number; y: number; larga: number; alto: number; grassetto?: boolean;
    /** righe al massimo (predefinita 1): la prima sta in y, le altre sotto */
    righe?: number }[];
  logo: { x: number; y: number; larga: number; alta: number; dati: string } | null;
  /** tabella delle revisioni, dal basso verso l'alto */
  revisioni: { x: number; y: number; larga: number; riga: number; righe: number } | null;
}

export const PENNE: Penne = {
  sezione: { spessore: 0.4, colore: "#000000" }, proiezione: { spessore: 0.13, colore: "#4a525c" },
  nascoste: { spessore: 0.1, colore: "#8c939b", tratteggio: [1, 1] }, quote: { spessore: 0.13, colore: "#1f4e79" },
  testi: { spessore: 0.18, colore: "#000000" }, segni: { spessore: 0.25, colore: "#d03238" },
  squadratura: { spessore: 0.5, colore: "#000000" },
};
export type { Riquadro };
