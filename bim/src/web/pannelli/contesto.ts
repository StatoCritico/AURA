import type { Motore } from "../adattatore/motore";
import type { Sezioni } from "../adattatore/sezioni";
import type { Misure } from "../adattatore/misure";
import type { Dintorni } from "../adattatore/dintorni";
import type { Ids } from "../adattatore/ids";
import type { Piante } from "../adattatore/piante";
import type { Scena } from "../dati/scena";
import type { Insieme } from "../dati/modello";
import type { DatiVista, Permesso, VersioneAperta } from "../tipi";

/** Ciò che i pannelli possono usare dell'applicazione. */
export interface Contesto {
  readonly motore: Motore;
  readonly scena: Scena;
  readonly sezioni: Sezioni;
  readonly misure: Misure;
  readonly ids: Ids;
  readonly piante: Piante;
  readonly dintorni: Dintorni;
  readonly versioni: VersioneAperta[];
  permesso: Permesso;
  sede: string | number | null;
  /** false se intanto l'app ha chiuso il pannello o cambiato modelli */
  puoScrivere(): boolean;
  /** ridisegna i segni sopra il modello (pianta, elementi isolati…) */
  aggiornaStato(): void;
  inquadra(s: Insieme | null): Promise<void>;
  /** solo questi gruppi, ognuno col suo colore, il resto in trasparenza; inquadra */
  primoPiano(gruppi: Insieme[]): Promise<void>;
  statoVista(): DatiVista;
  ripristinaVista(d: DatiVista): Promise<void>;
  /** apre un pannello; `aperto` dice quale lo è (null = nessuno) */
  apri(id: string): void;
  aperto(): string | null;
  /** una lente al volo con una regola per ogni valore della proprietà */
  nuovaLente(campo: string): void;
  riprova(versione: string): void;
  statoCaricamento(versione: string): StatoCaricamento | undefined;
}
export interface StatoCaricamento {
  stato: "scarica" | "prepara" | "pronto" | "errore";
  quota: number | null;
  testo: string;
}
export interface Pannello {
  readonly id: string;
  readonly titolo: string;
  readonly elemento: HTMLElement;
  /** più largo: contiene una tabella */
  readonly largo?: boolean;
  mostra?(): void;
  nascondi?(): void;
}
